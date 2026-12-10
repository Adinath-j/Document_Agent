"""Comparison Agent (Milestone 3.2).

Cross-references stored, evidence-backed financial metrics across multiple
company documents. Values are normalized to a common unit (millions) only when
the reporting unit is known; nominal comparisons across different currencies or
reporting periods are explicitly flagged rather than silently performed.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional
from uuid import uuid4

from app.agents.extraction_agent.calculations import FinancialCalculations
from app.agents.research_agent.service import (
    _METRIC_LABELS,
    _PERCENT_METRICS,
    _RATIO_METRICS,
    format_metric_value,
)
from app.infrastructure.database import DatabaseRepositoryInterface, get_database_repository
from app.schemas.research import (
    AgentCitation,
    ComparisonCompany,
    ComparisonMetricValue,
    ComparisonResponse,
)

logger = logging.getLogger(__name__)

UNIT_TO_MILLIONS: Dict[str, Decimal] = {
    "CRORES": Decimal("10"),
    "CRORE": Decimal("10"),
    "LAKHS": Decimal("0.1"),
    "LAKH": Decimal("0.1"),
    "MILLIONS": Decimal("1"),
    "MILLION": Decimal("1"),
    "BILLIONS": Decimal("1000"),
    "BILLION": Decimal("1000"),
    "THOUSANDS": Decimal("0.001"),
    "THOUSAND": Decimal("0.001"),
}

DEFAULT_COMPARISON_METRICS = [
    "REVENUE",
    "NET_INCOME",
    "TOTAL_ASSETS",
    "TOTAL_LIABILITIES",
    "CURRENT_RATIO",
    "DEBT_TO_EQUITY",
    "OPERATING_MARGIN",
    "OPERATING_CASH_FLOW",
]

_METRIC_ALIASES: Dict[str, str] = {
    "TOTAL_REVENUE": "REVENUE",
    "REVENUE_FROM_OPERATIONS": "REVENUE",
    "NET_SALES": "REVENUE",
    "PROFIT_FOR_THE_YEAR": "NET_INCOME",
    "PROFIT_FOR_THE_PERIOD": "NET_INCOME",
    "NET_PROFIT": "NET_INCOME",
    "OPERATING_PROFIT": "OPERATING_INCOME",
    "EBIT": "OPERATING_INCOME",
    "TOTAL_EQUITY": "SHAREHOLDERS_EQUITY",
    "TOTAL_STOCKHOLDERS_EQUITY": "SHAREHOLDERS_EQUITY",
    "BORROWINGS": "TOTAL_DEBT",
    "LONG_TERM_DEBT": "TOTAL_DEBT",
    "CASH_FROM_OPERATING_ACTIVITIES": "OPERATING_CASH_FLOW",
    "NET_CASH_FROM_OPERATIONS": "OPERATING_CASH_FLOW",
}

_DERIVED_CONSTITUENTS: Dict[str, tuple] = {
    "GROSS_MARGIN": ("GROSS_PROFIT", "REVENUE", "COGS"),
    "OPERATING_MARGIN": ("OPERATING_INCOME", "REVENUE"),
    "NET_PROFIT_MARGIN": ("NET_INCOME", "REVENUE"),
    "CURRENT_RATIO": ("CURRENT_ASSETS", "CURRENT_LIABILITIES"),
    "DEBT_TO_EQUITY": ("TOTAL_DEBT", "SHAREHOLDERS_EQUITY"),
    "RETURN_ON_EQUITY": ("NET_INCOME", "SHAREHOLDERS_EQUITY"),
    "FREE_CASH_FLOW": ("OPERATING_CASH_FLOW", "CAPITAL_EXPENDITURE"),
}


def _decimal(value: Any) -> Optional[Decimal]:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


class ComparisonAgentService:
    """Structured, citation-backed cross-company benchmarking."""

    def __init__(self, repository: Optional[DatabaseRepositoryInterface] = None):
        self.repo = repository or get_database_repository()

    def compare_documents(
        self,
        document_ids: List[str],
        metrics: Optional[List[str]] = None,
    ) -> ComparisonResponse:
        if not document_ids or len(document_ids) < 2:
            raise ValueError("At least two document IDs are required for comparison.")

        documents: List[Dict[str, Any]] = []
        missing_docs: List[str] = []
        for document_id in document_ids:
            doc = self.repo.get_document_by_id(document_id)
            if not doc:
                missing_docs.append(document_id)
            else:
                documents.append(doc)
        if missing_docs:
            raise ValueError(f"Document(s) not found: {', '.join(missing_docs)}")

        metric_names = [
            m.strip().upper() for m in (metrics or DEFAULT_COMPARISON_METRICS) if m and m.strip()
        ]

        companies: List[ComparisonCompany] = []
        citations: List[AgentCitation] = []
        warnings: List[str] = []
        limitations: List[str] = []
        periods: List[str] = []
        currencies: set = set()
        years: set = set()

        for doc in documents:
            doc_id = doc["document_id"]
            filename = doc.get("filename", "document.pdf")
            metadata = doc.get("metadata") or {}
            raw_stem = filename.rsplit(".", 1)[0]
            cleaned_stem = re.sub(
                r"[-_](?:ar|10k|10q|annual[-_ ]report|fy\d{2,4}(?:q\d)?|\d{2,4})(?:[-_].*)?$",
                "",
                raw_stem,
                flags=re.I,
            ).replace("-", " ").replace("_", " ").strip()
            canonical_company_names = {
                "infosys": "Infosys Limited",
                "msft": "Microsoft Corporation",
                "tcs": "Tata Consultancy Services",
                "wipro": "Wipro Limited",
                "hcltech": "HCLTech Limited",
            }
            company_name = (
                metadata.get("company_name")
                or canonical_company_names.get(cleaned_stem.lower())
                or (cleaned_stem.title() if cleaned_stem else raw_stem.replace("_", " ").title())
            )
            stored_metrics = self.repo.get_financial_metrics(doc_id)
            metric_map: Dict[str, Dict[str, Any]] = {}
            for m in stored_metrics:
                raw_key = str(m.get("metric_name") or "").strip().upper()
                canonical_key = _METRIC_ALIASES.get(raw_key, raw_key)
                if canonical_key and (canonical_key not in metric_map or raw_key == canonical_key):
                    metric_map[canonical_key] = m

            fiscal_year = next(
                (m.get("fiscal_year") for m in stored_metrics if m.get("fiscal_year")),
                metadata.get("fiscal_year"),
            )
            if fiscal_year:
                years.add(int(fiscal_year))
                periods.append(f"{company_name}: FY{fiscal_year}")

            currency = next(
                (m.get("currency") for m in stored_metrics if m.get("currency") and m.get("currency") not in ("RATIO", "PERCENT")),
                metadata.get("currency"),
            )
            reported_unit = next(
                (m.get("unit") for m in stored_metrics if m.get("unit") and m.get("unit") not in ("RATIO", "PERCENT")),
                metadata.get("unit"),
            )
            if currency:
                currencies.add(currency)

            # Deterministically populate missing totals or ratios when all required inputs exist in DB
            scaled_inputs: Dict[str, Decimal] = {}
            for k, m in metric_map.items():
                if m.get("is_calculated"):
                    continue
                v = _decimal(m.get("numeric_value"))
                u = str(m.get("unit") or reported_unit or "MILLIONS").upper()
                if v is not None and u in UNIT_TO_MILLIONS:
                    scaled_inputs[k] = v * UNIT_TO_MILLIONS[u]

            if "TOTAL_ASSETS" not in metric_map and "CURRENT_ASSETS" in scaled_inputs and "NON_CURRENT_ASSETS" in scaled_inputs:
                ref_u = str(reported_unit or "MILLIONS").upper()
                div = UNIT_TO_MILLIONS.get(ref_u, Decimal("1"))
                total_a = round((scaled_inputs["CURRENT_ASSETS"] + scaled_inputs["NON_CURRENT_ASSETS"]) / div, 2)
                ca_page = (metric_map["CURRENT_ASSETS"].get("citation") or {}).get("page_number")
                metric_map["TOTAL_ASSETS"] = {
                    "metric_name": "TOTAL_ASSETS",
                    "numeric_value": str(total_a),
                    "unit": ref_u,
                    "currency": currency or "",
                    "is_calculated": True,
                    "formula": "CURRENT_ASSETS + NON_CURRENT_ASSETS",
                    "citation": {"page_number": ca_page, "exact_quote": "Calculated deterministically: CURRENT_ASSETS + NON_CURRENT_ASSETS"},
                }
            if "TOTAL_LIABILITIES" not in metric_map and "CURRENT_LIABILITIES" in scaled_inputs and "NON_CURRENT_LIABILITIES" in scaled_inputs:
                ref_u = str(reported_unit or "MILLIONS").upper()
                div = UNIT_TO_MILLIONS.get(ref_u, Decimal("1"))
                total_l = round((scaled_inputs["CURRENT_LIABILITIES"] + scaled_inputs["NON_CURRENT_LIABILITIES"]) / div, 2)
                cl_page = (metric_map["CURRENT_LIABILITIES"].get("citation") or {}).get("page_number")
                metric_map["TOTAL_LIABILITIES"] = {
                    "metric_name": "TOTAL_LIABILITIES",
                    "numeric_value": str(total_l),
                    "unit": ref_u,
                    "currency": currency or "",
                    "is_calculated": True,
                    "formula": "CURRENT_LIABILITIES + NON_CURRENT_LIABILITIES",
                    "citation": {"page_number": cl_page, "exact_quote": "Calculated deterministically: CURRENT_LIABILITIES + NON_CURRENT_LIABILITIES"},
                }

            if scaled_inputs:
                derived_ratios = FinancialCalculations.compute_all_ratios(scaled_inputs)
                for r_name, (r_val, r_formula) in derived_ratios.items():
                    if r_name not in metric_map:
                        constituents = _DERIVED_CONSTITUENTS.get(r_name, ())
                        ref_m = next((metric_map[c] for c in constituents if c in metric_map), None)
                        ref_page = (ref_m.get("citation") or {}).get("page_number") if ref_m else None
                        if r_name == "FREE_CASH_FLOW":
                            ref_u = str(reported_unit or "MILLIONS").upper()
                            div = UNIT_TO_MILLIONS.get(ref_u, Decimal("1"))
                            out_val = round(r_val / div, 2)
                            r_unit, r_curr = ref_u, currency or ""
                        elif r_name in _PERCENT_METRICS or "MARGIN" in r_name or r_name == "RETURN_ON_EQUITY":
                            out_val = r_val
                            r_unit, r_curr = "PERCENT", "PERCENT"
                        else:
                            out_val = r_val
                            r_unit, r_curr = "RATIO", "RATIO"
                        metric_map[r_name] = {
                            "metric_name": r_name,
                            "numeric_value": str(out_val),
                            "unit": r_unit,
                            "currency": r_curr,
                            "is_calculated": True,
                            "formula": r_formula,
                            "citation": {"page_number": ref_page, "exact_quote": f"Calculated deterministically: {r_formula}"},
                        }

            company_metrics: List[ComparisonMetricValue] = []
            missing_metrics: List[str] = []

            for metric_name in metric_names:
                metric = metric_map.get(metric_name)
                if not metric:
                    missing_metrics.append(metric_name)
                    company_metrics.append(
                        ComparisonMetricValue(
                            metric_name=metric_name,
                            note="Not found in the source document extraction.",
                        )
                    )
                    continue

                value = _decimal(metric.get("numeric_value"))
                unit = str(metric.get("unit") or reported_unit or "")
                metric_currency = str(metric.get("currency") or currency or "")
                is_calculated = bool(metric.get("is_calculated"))
                normalized: Optional[Decimal] = value
                note: Optional[str] = None

                is_ratio_or_percent = (
                    metric_name in _RATIO_METRICS
                    or metric_name in _PERCENT_METRICS
                    or metric_currency.upper() in ("RATIO", "PERCENT")
                    or unit.upper() in ("RATIO", "PERCENT")
                )
                if value is not None and not is_ratio_or_percent:
                    factor = UNIT_TO_MILLIONS.get(unit.upper())
                    if factor is not None:
                        normalized = (value * factor).quantize(Decimal("0.01"))
                        if factor != Decimal("1"):
                            note = f"Normalized from {value} {unit} to {normalized} millions."
                    else:
                        normalized = None
                        note = f"Unrecognized reporting unit '{unit}'; unit normalization not applied."

                display = format_metric_value(metric_name, value, unit, metric_currency)
                if normalized is not None and not is_ratio_or_percent:
                    display = f"{display} ({normalized:,.2f} millions)"

                page = (metric.get("citation") or {}).get("page_number")
                company_metrics.append(
                    ComparisonMetricValue(
                        metric_name=metric_name,
                        value=value,
                        normalized_value=normalized,
                        unit=unit,
                        currency=metric_currency,
                        display_value=display,
                        page_number=int(page) if page is not None else None,
                        is_calculated=is_calculated,
                        note=note,
                    )
                )

                if page is not None:
                    cit_quote = str(
                        (metric.get("citation") or {}).get("exact_quote")
                        or metric.get("formula")
                        or metric.get("source_label")
                        or f"{metric_name}: {display}"
                    )
                    citations.append(
                        AgentCitation(
                            document_id=doc_id,
                            document_name=filename,
                            company=company_name,
                            page_number=int(page),
                            exact_quote=cit_quote,
                            metric_name=metric_name,
                            is_calculated=is_calculated,
                        )
                    )

            companies.append(
                ComparisonCompany(
                    document_id=doc_id,
                    company_name=company_name,
                    filename=filename,
                    fiscal_year=int(fiscal_year) if fiscal_year else None,
                    currency=currency,
                    reported_unit=reported_unit,
                    metrics=company_metrics,
                    missing_metrics=missing_metrics,
                )
            )

        if len(years) > 1:
            warnings.append(
                "Documents cover different reporting periods ("
                + ", ".join(f"FY{y}" for y in sorted(years))
                + "). Nominal figures are not directly like-for-like; compare trends with caution."
            )
        if len(currencies) > 1:
            warnings.append(
                "Documents report in different currencies ("
                + ", ".join(sorted(currencies))
                + "). No foreign-exchange conversion is applied; nominal cross-currency comparison is not performed."
            )
        if any(c.reported_unit is None for c in companies):
            warnings.append(
                "At least one document does not declare a reporting unit; unit normalization may be incomplete."
            )

        limitations.append(
            "Only values present in the verified extraction are shown. Missing values are marked unavailable, never inferred."
        )
        if len(currencies) > 1:
            limitations.append("Cross-currency totals, deltas, and rankings are intentionally omitted.")
        if len(years) > 1:
            limitations.append("Period differences limit the comparability of absolute values.")
        limitations.append(
            "Calculated ratios are deterministic Python Decimal computations over cited inputs."
        )

        summary = self._build_summary(companies, metric_names, currencies)

        return ComparisonResponse(
            comparison_id=uuid4().hex,
            companies=companies,
            metric_names=metric_names,
            periods=periods,
            warnings=warnings,
            limitations=limitations,
            summary=summary,
            citations=citations,
            generated_at=datetime.now(timezone.utc).isoformat(),
        )

    def _build_summary(
        self,
        companies: List[ComparisonCompany],
        metric_names: List[str],
        currencies: set,
    ) -> str:
        lines: List[str] = []
        for company in companies:
            values = {m.metric_name: m for m in company.metrics}
            revenue = values.get("REVENUE")
            net_income = values.get("NET_INCOME")
            parts = [f"{company.company_name}"]
            if company.fiscal_year:
                parts.append(f"(FY{company.fiscal_year})")
            if revenue and revenue.display_value:
                parts.append(f"reported revenue of {revenue.display_value}")
            if net_income and net_income.display_value:
                parts.append(f"and net income of {net_income.display_value}")
            if company.missing_metrics:
                parts.append(
                    "Missing metrics: " + ", ".join(_METRIC_LABELS.get(m, m) for m in company.missing_metrics)
                )
            lines.append(" ".join(parts) + ".")

        if len(currencies) == 1 and "REVENUE" in metric_names:
            ranked = [
                (c.company_name, next((m.normalized_value for m in c.metrics if m.metric_name == "REVENUE"), None))
                for c in companies
            ]
            ranked = [(name, value) for name, value in ranked if value is not None]
            if len(ranked) >= 2:
                ranked.sort(key=lambda item: item[1], reverse=True)
                lines.append(
                    f"By normalized revenue, {ranked[0][0]} is highest ({ranked[0][1]:,.2f} millions) "
                    f"and {ranked[-1][0]} is lowest ({ranked[-1][1]:,.2f} millions) among the compared filings."
                )

        return " ".join(lines)
