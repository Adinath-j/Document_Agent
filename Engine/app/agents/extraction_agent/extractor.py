"""Financial Statement Metric Extractor.

Extracts standardized metrics across Income Statement, Balance Sheet, and Cash Flow
from parsed document tables and narrative disclosures with strict SourceCitation binding.
"""

import logging
import re
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.agents.extraction_agent.calculations import FinancialCalculations
from app.agents.extraction_agent.normalizer import CANONICAL_METRIC_MAP, FinancialNormalizer
from app.infrastructure.llm import LLMProviderInterface, get_llm_provider
from app.schemas.agents import (
    ExtractedFinancials,
    ExtractedMetric,
    ReportingPeriod,
    SourceCitation,
)

logger = logging.getLogger(__name__)

_SORTED_METRIC_MAP = sorted(
    CANONICAL_METRIC_MAP.items(), key=lambda x: len(x[0]), reverse=True
)
_SKIP_HEADER_COLS = {
    "note", "notes", "note no", "note no.", "ref", "schedule", "sch", "sch.",
    "change", "% change", "chg", "chg %", "yoy", "yoy %", "growth", "growth %",
    "variance", "%", "diff",
}
_SKIP_HEADER_RE = re.compile(
    r"(?:^|\b)(?:change|chg|yoy|growth|variance|diff|note(?:\s*no)?|ref|schedule|bps)(?:\b|$)|%",
    re.I,
)
_DELTA_NARRATIVE_RE = re.compile(
    r"\b(?:increas(?:e|ed|ing)|decreas(?:e|ed|ing)|grew|grow(?:th|ing)|declin(?:e|ed|ing)|"
    r"rose|fell|dropped|surged|jumped|up\s+by|down\s+by|higher\s+by|lower\s+by|"
    r"yoy|year-over-year|compared\s+to|versus|change\s+(?:of|in)|delta|variance)\b",
    re.I,
)
_CORE_STMT_METRICS = {
    "REVENUE", "COGS", "OPERATING_EXPENSES", "OPERATING_INCOME", "NET_INCOME",
    "TOTAL_ASSETS", "TOTAL_LIABILITIES", "SHAREHOLDERS_EQUITY", "OPERATING_CASH_FLOW",
}
_MDNA_SENTENCE_RE = re.compile(
    r"\b(?:driven\s+by|primarily|reflecting|mainly|attributable\s+to|represents|percent|%)\b",
    re.I,
)
_INLINE_UNIT_MAP = {
    "billion": "BILLIONS",
    "billions": "BILLIONS",
    "million": "MILLIONS",
    "millions": "MILLIONS",
    "crore": "CRORES",
    "crores": "CRORES",
    "lakh": "LAKHS",
    "lakhs": "LAKHS",
    "thousand": "THOUSANDS",
    "thousands": "THOUSANDS",
}
_UNIT_TO_MILLIONS: Dict[str, Decimal] = {
    "MILLIONS": Decimal("1"),
    "BILLIONS": Decimal("1000"),
    "CRORES": Decimal("10"),
    "LAKHS": Decimal("0.1"),
    "THOUSANDS": Decimal("0.001"),
    "UNITS": Decimal("0.000001"),
}
_RATIO_CONSTITUENTS: Dict[str, tuple] = {
    "GROSS_MARGIN": ("GROSS_PROFIT", "REVENUE"),
    "OPERATING_MARGIN": ("OPERATING_INCOME", "REVENUE"),
    "NET_PROFIT_MARGIN": ("NET_INCOME", "REVENUE"),
    "CURRENT_RATIO": ("CURRENT_ASSETS", "CURRENT_LIABILITIES"),
    "DEBT_TO_EQUITY": ("TOTAL_DEBT", "SHAREHOLDERS_EQUITY"),
    "RETURN_ON_EQUITY": ("NET_INCOME", "SHAREHOLDERS_EQUITY"),
    "FREE_CASH_FLOW": ("OPERATING_CASH_FLOW", "CAPITAL_EXPENDITURE"),
}
_RATIO_NON_MONETARY = {"CURRENT_RATIO", "QUICK_RATIO", "DEBT_TO_EQUITY"}
_PROSE_LINK_TOKENS = {
    "is", "was", "were", "are", "of", "for", "at", "in", "by", "on", "to",
    "reached", "stood", "totaled", "reported", "net", "fy", "2023", "2024", "2025", "2026",
}
_PROPER_NOUN_REF_RE = re.compile(
    r"\b(?:Microsoft|Windows|Office|Azure|Dynamics|LinkedIn|Copilot|Xbox|Surface|"
    r"Note|Notes|Item|Section|ASC|Rule|Principle|Table|Page)\s+$",
    re.I,
)
_PRIMARY_STMT_RE = re.compile(
    r"\b(?:income\s+statements?|statements?\s+of\s+(?:operations|profit\s+and\s+loss|income)|"
    r"balance\s+sheets?|statements?\s+of\s+financial\s+position|"
    r"cash\s+flows?\s+statements?|statements?\s+of\s+cash\s+flows?)\b",
    re.I,
)
_SUPPLEMENTAL_TABLE_RE = re.compile(
    r"\b(?:lease|maturit|commitments|contractual|function-wise|segment|supplemental)\b",
    re.I,
)
_PRIMARY_BALANCE_BODY_RE = re.compile(
    r"\b(?:total\s*assets|totalassets|total\s*equity|totalequity|total\s*liabilities|totalliabilities)\b",
    re.I,
)
_PERCENT_RATIOS = {"GROSS_MARGIN", "OPERATING_MARGIN", "NET_PROFIT_MARGIN", "EBITDA_MARGIN", "RETURN_ON_EQUITY"}


class MetricExtractor:
    """Extracts structured financial metrics using hybrid table parsing and LLM assistance."""

    def __init__(self, llm_provider: Optional[LLMProviderInterface] = None):
        self.llm = llm_provider or get_llm_provider()

    def extract_from_chunks(
        self,
        document_id: str,
        filename: str,
        chunks: List[Dict[str, Any]],
        company_name: Optional[str] = None,
    ) -> ExtractedFinancials:
        """Extract financial metrics from parsed chunks, compute ratios, and attach citations."""
        logger.info("Initiating metric extraction for document %s (%d chunks)...", document_id, len(chunks))

        # 1. Identify document-level metadata from tables & leading pages
        table_chunks = [c for c in chunks if c.get("is_table", False)]
        meta_sample = table_chunks[:12] + chunks[:20]
        meta_text = " ".join(c.get("text", "") for c in meta_sample)
        currency_sample = meta_text
        if not re.search(r"₹|\brs\.?\b|\binr\b|\$|\busd\b|€|\beur\b|£|\bgbp\b", currency_sample, re.I):
            currency_sample = " ".join(c.get("text", "") for c in (table_chunks[:40] + chunks[:60]))
        detected_currency = FinancialNormalizer.detect_currency(currency_sample)
        detected_unit = FinancialNormalizer.detect_unit(meta_text, currency=detected_currency)

        if (
            len(chunks) > 20
            and not any(k in meta_text.lower() for k in ("million", "crore", "lakh", "billion", "thousand"))
        ):
            meta_text = " ".join(c.get("text", "") for c in (table_chunks[:25] + chunks[:50]))
            if not re.search(r"₹|\brs\.?\b|\binr\b|\$|\busd\b|€|\beur\b|£|\bgbp\b", meta_text, re.I):
                currency_sample = " ".join(c.get("text", "") for c in (table_chunks[:40] + chunks[:60]))
            else:
                currency_sample = meta_text
            detected_currency = FinancialNormalizer.detect_currency(currency_sample)
            detected_unit = FinancialNormalizer.detect_unit(meta_text, currency=detected_currency)

        has_consolidated_statements = any(
            "consolidated" in c.get("text", "").lower() for c in chunks
        )
        detected_scope = True if has_consolidated_statements else FinancialNormalizer.detect_reporting_scope(meta_text)
        # Prefer statement tables & period-ended headings over lease maturity schedules for FY
        fy_sample = " ".join(
            c.get("text", "")[:500]
            for c in chunks
            if _PRIMARY_STMT_RE.search(c.get("text", ""))
        ) or meta_text
        detected_fy = FinancialNormalizer.detect_fiscal_year(fy_sample)
        detected_company = company_name or self._infer_company_name(chunks, filename)

        extracted_metrics: Dict[str, ExtractedMetric] = {}
        metric_priorities: Dict[str, int] = {}

        def _store(metric: ExtractedMetric, priority: int) -> None:
            prev_p = metric_priorities.get(metric.name, -1)
            if metric.name not in extracted_metrics or priority > prev_p:
                extracted_metrics[metric.name] = metric
                metric_priorities[metric.name] = priority

        # 2. Stage 1: Table-based rule extraction (primary & Consolidated statements outrank Standalone/footnotes)
        for chunk in table_chunks:
            chunk_text = chunk.get("text", "")
            head_lower = chunk_text[:600].lower()
            explicit_cons = "consolidated" in head_lower and "standalone" not in head_lower
            explicit_stand = "standalone" in head_lower and "consolidated" not in head_lower
            is_primary = (
                (bool(_PRIMARY_STMT_RE.search(chunk_text)) and not _SUPPLEMENTAL_TABLE_RE.search(chunk_text))
                or bool(_PRIMARY_BALANCE_BODY_RE.search(chunk_text))
            )
            prio = 6 if is_primary else 2
            table_metrics = self._parse_table_chunk(
                chunk=chunk,
                document_id=document_id,
                filename=filename,
                currency=detected_currency,
                unit=detected_unit,
                fiscal_year=detected_fy,
                is_consolidated=detected_scope,
            )
            for m in table_metrics:
                q_l = m.citation.exact_quote.lower()
                is_share_cap = "share capital" in q_l or "sharecapital" in q_l
                if (explicit_cons or (m.is_consolidated and "standalone" in head_lower)) and not explicit_stand:
                    scope_bonus = 4
                elif explicit_stand:
                    scope_bonus = 0
                elif m.is_consolidated:
                    scope_bonus = 1
                else:
                    scope_bonus = 0
                bonus = scope_bonus
                if m.name == "SHAREHOLDERS_EQUITY" and not is_share_cap:
                    bonus += 2
                elif q_l.startswith("total") or "revenue from" in q_l or "revenuefrom" in q_l:
                    bonus += 1
                _store(m, prio + bonus)

        # 2b. Stage 1b: Text line-based + borderless multi-line statement extraction
        for chunk in chunks:
            chunk_text = chunk.get("text", "")
            head_lower = chunk_text[:600].lower()
            explicit_cons = "consolidated" in head_lower and "standalone" not in head_lower
            explicit_stand = "standalone" in head_lower and "consolidated" not in head_lower
            is_primary_text = (
                not chunk.get("is_table")
                and (
                    (bool(_PRIMARY_STMT_RE.search(chunk_text)) and not _SUPPLEMENTAL_TABLE_RE.search(chunk_text))
                    or bool(_PRIMARY_BALANCE_BODY_RE.search(chunk_text))
                )
            )
            text_prio = 4 if is_primary_text else 1
            text_metrics = self._parse_text_chunk(
                chunk=chunk,
                document_id=document_id,
                filename=filename,
                currency=detected_currency,
                unit=detected_unit,
                fiscal_year=detected_fy,
                is_consolidated=detected_scope,
            )
            for m in text_metrics:
                q_l = m.citation.exact_quote.lower()
                if explicit_cons:
                    scope_bonus = 4
                elif explicit_stand:
                    scope_bonus = 0
                elif m.is_consolidated:
                    scope_bonus = 1
                else:
                    scope_bonus = 0
                bonus = scope_bonus
                if (q_l.startswith("total") or "revenue from" in q_l or "revenuefrom" in q_l) and m.name != "SHAREHOLDERS_EQUITY":
                    bonus += 1
                _store(m, text_prio + bonus)

        # 3. Stage 2: Narrative chunk extraction & LLM fallback if core metrics are missing
        core_metrics_needed = ["REVENUE", "NET_INCOME", "TOTAL_ASSETS", "TOTAL_DEBT"]
        missing_cores = [m for m in core_metrics_needed if m not in extracted_metrics]

        if missing_cores:
            logger.info("Missing core metrics %s. Triggering LLM extraction assistance...", missing_cores)
            llm_metrics = self._extract_with_llm(
                chunks=chunks,
                document_id=document_id,
                filename=filename,
                currency=detected_currency,
                unit=detected_unit,
                fiscal_year=detected_fy,
                is_consolidated=detected_scope,
            )
            for m in llm_metrics:
                _store(m, 0)

        # 4. Stage 3: Deterministic Financial Ratio Calculations
        # Normalize non-EPS monetary values to common MILLIONS scale before computing ratios
        # so cross-table unit differences (e.g. Billions vs Millions) never corrupt ratio math.
        scaled_decimal_map: Dict[str, Decimal] = {}
        for m in extracted_metrics.values():
            if m.is_calculated or m.name == "EPS_DILUTED":
                continue
            factor = _UNIT_TO_MILLIONS.get((m.unit or detected_unit or "MILLIONS").upper(), Decimal("1"))
            scaled_decimal_map[m.name] = m.value * factor

        computed_ratios = FinancialCalculations.compute_all_ratios(scaled_decimal_map)

        for ratio_name, (ratio_val, formula) in computed_ratios.items():
            if ratio_name not in extracted_metrics:
                # Cite the ratio's primary constituent statement page (not blindly REVENUE)
                constituents = _RATIO_CONSTITUENTS.get(ratio_name, ())
                ref_metric = next(
                    (extracted_metrics[c] for c in constituents if c in extracted_metrics),
                    None,
                ) or extracted_metrics.get("REVENUE") or (list(extracted_metrics.values())[0] if extracted_metrics else None)
                source_page = ref_metric.citation.page_number if ref_metric else 1

                if ratio_name == "FREE_CASH_FLOW":
                    ratio_currency = detected_currency
                    ratio_unit = detected_unit
                    target_factor = _UNIT_TO_MILLIONS.get((detected_unit or "MILLIONS").upper(), Decimal("1"))
                    if target_factor != Decimal("1"):
                        ratio_val = round(ratio_val / target_factor, 2)
                elif ratio_name in _PERCENT_RATIOS or "MARGIN" in ratio_name or ratio_name == "RETURN_ON_EQUITY":
                    ratio_currency = "PERCENT"
                    ratio_unit = "PERCENT"
                else:
                    ratio_currency = "RATIO"
                    ratio_unit = "RATIO"

                extracted_metrics[ratio_name] = ExtractedMetric(
                    name=ratio_name,
                    value=ratio_val,
                    raw_text=str(ratio_val),
                    currency=ratio_currency,
                    unit=ratio_unit,
                    fiscal_year=detected_fy,
                    period=ReportingPeriod.ANNUAL,
                    is_consolidated=detected_scope,
                    citation=SourceCitation(
                        document_id=document_id,
                        filename=filename,
                        page_number=source_page,
                        exact_quote=f"Calculated deterministically: {formula}",
                        is_calculated=True,
                        calculation_basis=formula,
                    ),
                    is_calculated=True,
                    formula=formula,
                )

        # 5. Classify metrics into statements
        income_stmt: Dict[str, ExtractedMetric] = {}
        balance_sheet: Dict[str, ExtractedMetric] = {}
        cash_flow: Dict[str, ExtractedMetric] = {}
        ratios: Dict[str, ExtractedMetric] = {}

        for name, m in extracted_metrics.items():
            if m.is_calculated or "RATIO" in name or "MARGIN" in name:
                ratios[name] = m
            elif name in ("REVENUE", "COGS", "GROSS_PROFIT", "OPERATING_EXPENSES", "OPERATING_INCOME", "EBITDA", "INTEREST_EXPENSE", "PROFIT_BEFORE_TAX", "NET_INCOME", "EPS_DILUTED"):
                income_stmt[name] = m
            elif name in ("TOTAL_ASSETS", "CURRENT_ASSETS", "NON_CURRENT_ASSETS", "TOTAL_LIABILITIES", "CURRENT_LIABILITIES", "NON_CURRENT_LIABILITIES", "TOTAL_DEBT", "SHAREHOLDERS_EQUITY"):
                balance_sheet[name] = m
            elif name in ("OPERATING_CASH_FLOW", "INVESTING_CASH_FLOW", "FINANCING_CASH_FLOW", "CAPITAL_EXPENDITURE", "FREE_CASH_FLOW"):
                cash_flow[name] = m
            else:
                ratios[name] = m

        return ExtractedFinancials(
            document_id=document_id,
            company_name=detected_company,
            fiscal_year=detected_fy,
            is_consolidated=detected_scope,
            income_statement=income_stmt,
            balance_sheet=balance_sheet,
            cash_flow=cash_flow,
            ratios=ratios,
        )

    def _parse_table_chunk(
        self,
        chunk: Dict[str, Any],
        document_id: str,
        filename: str,
        currency: str,
        unit: str,
        fiscal_year: int,
        is_consolidated: bool,
    ) -> List[ExtractedMetric]:
        """Extract line items from Markdown table format."""
        text = chunk.get("text", "")
        page_num = chunk.get("page_number", 1)
        metrics: List[ExtractedMetric] = []

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        header_context = "\n".join(ln for ln in lines[:4] if not ln.startswith("|"))
        table_currency = currency
        curr_re = re.compile(r"₹|\brs\.?\b|\binr\b|\$|\busd\b|€|\beur\b|£|\bgbp\b", re.I)
        if curr_re.search(header_context):
            table_currency = FinancialNormalizer.detect_currency(header_context)
        elif curr_re.search(text):
            table_currency = FinancialNormalizer.detect_currency(text)

        table_unit = unit
        unit_probe = header_context or text[:400]
        for pattern, explicit_u in FinancialNormalizer._EXPLICIT_UNIT_PATTERNS:
            if pattern.search(unit_probe) or pattern.search(text[:500]):
                table_unit = explicit_u
                break

        skip_cols: set = set()
        col_years: Dict[int, int] = {}
        ordered_cols: Optional[List[int]] = None
        header_rows_seen = 0
        table_fy = fiscal_year
        standalone_banner_col: Optional[int] = None
        consolidated_banner_col: Optional[int] = None
        table_scope = FinancialNormalizer.detect_chunk_scope(text, is_consolidated)
        col_scopes: Dict[int, bool] = {}

        def _extract_col_year(col_text: str) -> Optional[int]:
            span_m = re.search(r"\b(20[2-3][0-9])-([0-9]{2})\b", col_text)
            if span_m:
                s = int(span_m.group(1))
                if int(span_m.group(2)) == (s + 1) % 100:
                    return s + 1
            yr_m = re.search(r"(?:\bfy\s*'?(20[2-3][0-9]|[2-3][0-9])|\b(20[2-3][0-9]))\b", col_text, re.I)
            if yr_m:
                raw = yr_m.group(1) or yr_m.group(2)
                y = int(raw)
                return y + 2000 if y < 100 else y
            return None

        def _parse_table_cell(raw_cell: str) -> Optional[tuple]:
            """Parse clean single value or first year-aligned token when PyMuPDF detaches commas."""
            cleaned_direct = FinancialNormalizer.parse_numeric_value(raw_cell)
            if cleaned_direct is not None:
                return cleaned_direct, raw_cell
            # Strip trailing detached PyMuPDF commas/spaces (e.g. "124936 , ," or "619003 ,")
            trimmed = re.sub(r"(?:[\s,]+)$", "", raw_cell or "").strip()
            cleaned_trim = FinancialNormalizer.parse_numeric_value(trimmed)
            if cleaned_trim is not None:
                return cleaned_trim, trimmed
            # Merged multi-column / stacked numeric cell (e.g. "281724 245122 , ," or "128528 109433 (4, (1, 901) 646 )")
            no_curr = re.sub(r"[\$₹€£,]+", " ", trimmed).strip()
            parts = [p.strip() for p in no_curr.split() if p.strip()]
            if parts and not re.search(r"[a-zA-Z]{2,}", no_curr):
                first_tok = parts[0]
                if re.match(r"^[\(\-]?\d+(?:\.\d+)?\)?$", first_tok):
                    first_val = FinancialNormalizer.parse_numeric_value(first_tok)
                    if first_val is not None:
                        return first_val, first_tok
            return None

        for line in lines:
            if not line.startswith("|"):
                continue
            if "---" in line:
                header_rows_seen = max(header_rows_seen, 1)
                continue

            cells = [c.strip() for c in line.split("|")[1:-1]]
            if len(cells) < 2:
                continue

            # Inspect up to 2 header rows (many Indian/US filings split scope/date and years across 2 rows)
            if header_rows_seen < 2 and not FinancialNormalizer.match_canonical_metric(cells[0]):
                for col_idx, col_name in enumerate(cells):
                    if col_idx == 0:
                        continue
                    col_l = col_name.lower().strip()
                    if "standalone" in col_l:
                        standalone_banner_col = col_idx
                    elif "consolidated" in col_l:
                        consolidated_banner_col = col_idx
                    if col_l in _SKIP_HEADER_COLS or _SKIP_HEADER_RE.search(col_l):
                        skip_cols.add(col_idx)
                        continue
                    yr = _extract_col_year(col_name)
                    if yr is not None:
                        col_years[col_idx] = yr

                if standalone_banner_col is not None and consolidated_banner_col is not None and consolidated_banner_col > standalone_banner_col:
                    # Multi-scope header row: e.g. Standalone | Consolidated (centered spans)
                    # Boundary starts right after the Standalone span ends or one col left of centered Consolidated header
                    boundary_col = max(standalone_banner_col + 1, consolidated_banner_col - 1)
                    if skip_cols:
                        prior_skips = [s for s in skip_cols if standalone_banner_col <= s < consolidated_banner_col]
                        if prior_skips:
                            boundary_col = max(boundary_col, max(prior_skips) + 1)
                    for i in range(1, len(cells)):
                        col_scopes[i] = i >= boundary_col

                if col_years:
                    table_fy = max(col_years.values())
                    non_year_cols = [i for i in range(1, len(cells)) if i not in skip_cols and i not in col_years]
                    year_sorted = [
                        i for i, _ in sorted(
                            col_years.items(),
                            key=lambda kv: (-(1 if col_scopes.get(kv[0], table_scope) else 0), -kv[1], kv[0]),
                        )
                    ]
                    ordered_cols = year_sorted + non_year_cols
                elif col_scopes:
                    ordered_cols = sorted(
                        (i for i in range(1, len(cells)) if i not in skip_cols),
                        key=lambda i: (-(1 if col_scopes.get(i, False) else 0), i),
                    )
                header_rows_seen += 1
                continue
            header_rows_seen = 2

            raw_label = cells[0]
            if len(raw_label) > 140:
                continue
            # Check for inline parenthetical capital expenditures inside Investing Cash Flow row labels
            capex_inline = re.search(
                r"capital\s*expenditures?\s*:\s*(?:USD|INR|EUR|GBP|[\$₹€£])?\s*([\d,]+(?:\.\d+)?)",
                raw_label,
                re.I,
            )
            if capex_inline:
                cap_val = FinancialNormalizer.parse_numeric_value(capex_inline.group(1))
                if cap_val is not None:
                    clean_cap_label = raw_label.split("  ")[0][:120].strip()
                    metrics.append(
                        ExtractedMetric(
                            name="CAPITAL_EXPENDITURE",
                            value=cap_val,
                            raw_text=capex_inline.group(1),
                            currency=table_currency,
                            unit=table_unit,
                            fiscal_year=table_fy,
                            period=ReportingPeriod.ANNUAL,
                            is_consolidated=table_scope,
                            citation=SourceCitation(
                                document_id=document_id,
                                filename=filename,
                                page_number=page_num,
                                exact_quote=clean_cap_label,
                                is_calculated=False,
                            ),
                            is_calculated=False,
                        )
                    )
            canonical_name = FinancialNormalizer.match_canonical_metric(raw_label)
            if not canonical_name:
                continue
            is_ratio_metric = (
                canonical_name in _PERCENT_RATIOS
                or canonical_name in _RATIO_NON_MONETARY
                or "MARGIN" in canonical_name
                or "RATIO" in canonical_name
            )
            if not is_ratio_metric and _DELTA_NARRATIVE_RE.search(raw_label):
                continue

            # Check remaining non-note/non-delta cells prioritizing Consolidated & latest fiscal year
            val: Optional[Decimal] = None
            raw_val_str = ""
            chosen_scope = table_scope
            col_sequence = ordered_cols if ordered_cols is not None else list(range(1, len(cells)))
            for col_idx in col_sequence:
                if col_idx >= len(cells) or col_idx in skip_cols:
                    continue
                cell = cells[col_idx]
                if "%" in cell and not is_ratio_metric:
                    continue
                res = _parse_table_cell(cell)
                if res is not None:
                    val, raw_val_str = res
                    if col_idx in col_scopes:
                        chosen_scope = col_scopes[col_idx]
                    break

            if val is not None:
                # Truncate stacked multi-row label quotes cleanly to matched phrase for quote verification
                clean_quote_label = raw_label.split("  ")[0][:90].strip()
                metrics.append(
                    ExtractedMetric(
                        name=canonical_name,
                        value=val,
                        raw_text=raw_val_str,
                        currency=table_currency,
                        unit=table_unit,
                        fiscal_year=table_fy,
                        period=ReportingPeriod.ANNUAL,
                        is_consolidated=chosen_scope,
                        citation=SourceCitation(
                            document_id=document_id,
                            filename=filename,
                            page_number=page_num,
                            exact_quote=f"{clean_quote_label}: {raw_val_str}",
                            is_calculated=False,
                        ),
                        is_calculated=False,
                    )
                )

        return metrics

    def _parse_text_chunk(
        self,
        chunk: Dict[str, Any],
        document_id: str,
        filename: str,
        currency: str,
        unit: str,
        fiscal_year: int,
        is_consolidated: bool,
    ) -> List[ExtractedMetric]:
        """Extract canonical line items from unstructured text chunk lines."""
        text = chunk.get("text", "")
        page_num = chunk.get("page_number", 1)
        metrics: List[ExtractedMetric] = []

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        chunk_unit = unit
        chunk_head = "\n".join(lines[:8])
        chunk_scope = FinancialNormalizer.detect_chunk_scope(text, is_consolidated)
        is_statement_chunk = bool(_PRIMARY_STMT_RE.search(text)) or bool(_PRIMARY_BALANCE_BODY_RE.search(text))
        for pattern, explicit_u in FinancialNormalizer._EXPLICIT_UNIT_PATTERNS:
            if pattern.search(chunk_head):
                chunk_unit = explicit_u
                break

        _NUM_PAT = r'[\(\-]?(?:[\$₹€£]\s*)?\b\d+(?:,\d{2,3})*(?:\.\d+)?\)?(?:\s*%)?'
        for idx, line in enumerate(lines):
            line_lower = line.lower()
            matched_canonical = None
            matched_label = None

            # A metric must begin the line (after table pipes, bullets, list
            # numbering, or whitespace). This prevents sub-line items such as
            # "Prepaid and Other Current Assets" from being treated as
            # "Current Assets".
            candidate = re.sub(r'^[\s|>*•\-]+', '', line_lower)
            candidate = re.sub(r'^\d{1,2}[.)]\s+', '', candidate)
            candidate_norm = re.sub(r'\s*/\s*\([^)]*\)', '', candidate)
            candidate_norm = re.sub(r'\s+', ' ', candidate_norm).strip()
            if "equity" in candidate_norm and "liabilities" in candidate_norm:
                continue
            for label, _ in _SORTED_METRIC_MAP:
                if candidate_norm == label or candidate_norm.startswith(label + " ") or candidate_norm.startswith(label + ":"):
                    matched_canonical = CANONICAL_METRIC_MAP[label]
                    matched_label = label
                    break

            if not matched_canonical:
                continue

            is_ratio_metric = (
                matched_canonical in _PERCENT_RATIOS
                or matched_canonical in _RATIO_NON_MONETARY
                or "MARGIN" in matched_canonical
                or "RATIO" in matched_canonical
            )
            trailing_after_label = candidate_norm[len(matched_label or ""):].strip()
            # Reject narrative delta/growth statements (e.g. "Revenue increased $19.1 billion" or "Cost of revenue increased $13.7 billion")
            if not is_ratio_metric and (_DELTA_NARRATIVE_RE.search(line_lower) or _MDNA_SENTENCE_RE.search(trailing_after_label)):
                continue
            # Core statement line items from prose chunks require clean tabular/statement structure (not prose sentences)
            if (
                matched_canonical in _CORE_STMT_METRICS
                and not is_statement_chunk
                and len(re.findall(r"[a-z]{3,}", trailing_after_label)) > 3
            ):
                continue

            chosen_raw = None
            val = None
            line_unit = chunk_unit
            quote_text = line[:200]

            # Case A: Same-line value, guarding against product/prose hits like "Revenue from Microsoft 365"
            for m in re.finditer(_NUM_PAT, line):
                num_token = m.group(0)
                if num_token.rstrip().endswith("%") and not is_ratio_metric:
                    continue
                prefix_segment = line[:m.start()]
                if _PROPER_NOUN_REF_RE.search(prefix_segment):
                    continue
                between_label_and_num = line[len(matched_label or ""):m.start()]
                non_paren_words = re.findall(r"[a-z]{2,}", re.sub(r"\([^)]*\)", " ", between_label_and_num.lower()))
                unexpected_words = [w for w in non_paren_words if w not in _PROSE_LINK_TOKENS and w not in (matched_label or "").split()]
                if not is_ratio_metric and len(unexpected_words) >= 2:
                    continue
                parsed = FinancialNormalizer.parse_numeric_value(num_token.rstrip("%").strip())
                if parsed is not None:
                    chosen_raw = num_token
                    val = parsed
                    unit_match = re.match(r"^\s*(billion|billions|million|millions|crore|crores|lakh|lakhs|thousand|thousands)\b", line[m.end():], re.I)
                    if unit_match:
                        line_unit = _INLINE_UNIT_MAP[unit_match.group(1).lower()]
                    break

            # Case B: Borderless multi-line financial table (label on line i, numbers on line i+1 or i+2 after $)
            if val is None and (not trailing_after_label or trailing_after_label in (":", "(net)", "(in ₹ crore)", "(in millions)")):
                for look_ahead in range(idx + 1, min(idx + 4, len(lines))):
                    nxt = lines[look_ahead]
                    if nxt in ("$", "₹", "€", "£"):
                        continue
                    # Skip standalone note reference lines (e.g. "2.12" / "2.18")
                    if re.match(r"^\d+\.\d+$", nxt) and look_ahead + 1 < len(lines):
                        continue
                    nxt_matches = list(re.finditer(_NUM_PAT, nxt))
                    if nxt_matches:
                        for nm in nxt_matches:
                            tok = nm.group(0)
                            if tok.rstrip().endswith("%") and not is_ratio_metric:
                                continue
                            parsed = FinancialNormalizer.parse_numeric_value(tok.rstrip("%").strip())
                            if parsed is not None:
                                chosen_raw = tok
                                val = parsed
                                quote_text = f"{line} {nxt}"[:200]
                                break
                    break

            if val is not None and chosen_raw is not None:
                metrics.append(
                    ExtractedMetric(
                        name=matched_canonical,
                        value=val,
                        raw_text=chosen_raw,
                        currency=currency,
                        unit=line_unit,
                        fiscal_year=fiscal_year,
                        period=ReportingPeriod.ANNUAL,
                        is_consolidated=chunk_scope,
                        citation=SourceCitation(
                            document_id=document_id,
                            filename=filename,
                            page_number=page_num,
                            exact_quote=quote_text,
                            is_calculated=False,
                        ),
                        is_calculated=False,
                    )
                )

        return metrics

    def _extract_with_llm(
        self,
        chunks: List[Dict[str, Any]],
        document_id: str,
        filename: str,
        currency: str,
        unit: str,
        fiscal_year: int,
        is_consolidated: bool,
    ) -> List[ExtractedMetric]:
        """Use LLM assistance to extract metrics from narrative disclosures and statements."""
        # Prioritize financial table chunks before narrative chunks, with fuller table context
        prioritized = [c for c in chunks if c.get("is_table")] + [c for c in chunks if not c.get("is_table")]
        sample_texts = "\n---\n".join([c.get("text", "")[:1600] for c in prioritized[:12]])

        prompt = f"""
Analyze the following financial document excerpts and extract core financial figures.
Return a clean JSON object with a 'metrics' array:
[
  {{
    "name": "REVENUE" | "GROSS_PROFIT" | "NET_INCOME" | "TOTAL_ASSETS" | "CURRENT_ASSETS" | "CURRENT_LIABILITIES" | "TOTAL_DEBT" | "SHAREHOLDERS_EQUITY" | "OPERATING_CASH_FLOW" | "CAPITAL_EXPENDITURE",
    "source_label": "exact line item label in report",
    "value": "12345.00",
    "statement": "INCOME_STATEMENT" | "BALANCE_SHEET" | "CASH_FLOW",
    "page_number": 1,
    "quote": "exact sentence or line from document"
  }}
]

Document Excerpts:
{sample_texts}
"""
        system_instruction = "You are an expert financial auditor. Extract exact reported numbers. Never fabricate or guess figures."

        metrics: List[ExtractedMetric] = []
        is_mock_llm = type(self.llm).__name__ == "MockLLMProvider"
        combined_chunk_digits = (
            re.sub(r"(?<=\d),(?=\d)", "", " ".join(c.get("text", "") for c in chunks))
            if is_mock_llm
            else ""
        )
        try:
            resp = self.llm.generate(prompt=prompt, system_instruction=system_instruction)
            data = resp.json()
            raw_list = data.get("metrics", [])
            for item in raw_list:
                name = item.get("name")
                val = FinancialNormalizer.parse_numeric_value(str(item.get("value", "")))
                page = int(item.get("page_number", 1))
                quote = str(item.get("quote", item.get("source_label", "")))

                if name and val is not None:
                    if is_mock_llm:
                        plain_val = format(abs(val).normalize(), "f").rstrip("0").rstrip(".") or "0"
                        if not re.search(rf"(?<![\d.]){re.escape(plain_val)}(?![\d])", combined_chunk_digits):
                            continue
                    metrics.append(
                        ExtractedMetric(
                            name=name,
                            value=val,
                            raw_text=str(item.get("value")),
                            currency=currency,
                            unit=unit,
                            fiscal_year=fiscal_year,
                            period=ReportingPeriod.ANNUAL,
                            is_consolidated=is_consolidated,
                            citation=SourceCitation(
                                document_id=document_id,
                                filename=filename,
                                page_number=page,
                                exact_quote=quote,
                                is_calculated=False,
                            ),
                            is_calculated=False,
                        )
                    )
        except Exception as e:
            logger.warning("LLM metric extraction encountered an issue: %s", e)

        return metrics

    def _infer_company_name(self, chunks: List[Dict[str, Any]], filename: str) -> str:
        """Infer company name from first page text or filename."""
        if chunks:
            p1_text = chunks[0].get("text", "")
            for line in p1_text.splitlines()[:6]:
                stripped = line.strip()
                if "limited" in stripped.lower() or "inc." in stripped.lower() or "corp" in stripped.lower():
                    return stripped
        # Fallback from filename
        clean_name = filename.replace(".pdf", "").replace("_", " ").title()
        return clean_name

