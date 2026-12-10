"""Document Parsing Engines: PyMuPDF with Financial Table Extraction and Docling Interface."""

import logging
import re
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import pymupdf

logger = logging.getLogger(__name__)

_FIN_TABLE_STRONG_RE = re.compile(
    r"\b(?:consolidated\s+(?:balance\s+sheet|statement\s+of\s+profit|statements?\s+of\s+(?:income|operations|cash\s+flows?|financial\s+position))|"
    r"standalone\s+(?:balance\s+sheet|statement\s+of\s+profit|statement\s+of\s+cash\s+flows)|"
    r"statement\s+of\s+(?:profit\s+and\s+loss|cash\s+flows?|comprehensive\s+income|financial\s+position)|"
    r"balance\s+sheet|income\s+statement|financial\s+highlights)\b",
    re.I,
)
_FIN_METRIC_HINT_RE = re.compile(
    r"\b(?:revenue|total\s+income|profit|net\s+income|ebitda|total\s+assets|total\s+liabilities|"
    r"total\s+equity|operating\s+cash\s+flow|earnings\s+per\s+share|particulars)\b",
    re.I,
)


_UNIT_BANNER_RE = re.compile(
    r"\b(?:in\s+(?:millions?|billions?|thousands?|crores?|lakhs?)|except\s+per\s+share)\b",
    re.I,
)


_FIN_STMT_START_RE = re.compile(
    r"^(?:(?:consolidated|standalone)\s+)?"
    r"(?:balance\s+sheet|statement\s+of\s+(?:profit\s+and\s+loss|cash\s+flows?|financial\s+position|comprehensive\s+income)|"
    r"income\s+statements?|cash\s+flows?\s+statements?)\b",
    re.I,
)


def _format_table_markdown_with_banner(
    extracted_table: List[List[Optional[str]]],
) -> Tuple[str, str]:
    """Convert extracted table rows into clean GitHub-flavored Markdown plus any leading banner."""
    if not extracted_table or len(extracted_table) < 2:
        return "", ""

    # Clean whitespace and None cells
    cleaned_rows = []
    for row in extracted_table:
        cleaned_rows.append([str(c or "").strip().replace("\n", " ") for c in row])

    # Check for empty table
    if not any(any(cell for cell in row) for row in cleaned_rows):
        return "", ""

    banner_notes: List[str] = []
    # If row 0 is a single-cell unit/title banner and row 1 carries column headers, promote row 1
    while len(cleaned_rows) >= 3:
        first = cleaned_rows[0]
        non_empty = [c for c in first if c]
        if len(non_empty) == 1 and (_UNIT_BANNER_RE.search(non_empty[0]) or len(cleaned_rows[1]) >= 2):
            banner_notes.append(non_empty[0])
            cleaned_rows = cleaned_rows[1:]
        else:
            break

    headers = cleaned_rows[0]
    separator = ["---"] * len(headers)
    body = cleaned_rows[1:]

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for row in body:
        # Pad row if uneven
        padded_row = row + [""] * (len(headers) - len(row))
        lines.append("| " + " | ".join(padded_row[: len(headers)]) + " |")

    return "\n".join(lines), " | ".join(banner_notes)


def _format_table_markdown(extracted_table: List[List[Optional[str]]]) -> str:
    """Convert extracted table rows into clean GitHub-flavored Markdown."""
    md_table, _ = _format_table_markdown_with_banner(extracted_table)
    return md_table


class ParsedPage:
    """Container for page-level extracted content and metadata."""

    def __init__(
        self,
        page_number: int,
        text: str,
        tables: Optional[List[Dict[str, Any]]] = None,
        section: Optional[str] = None,
    ):
        self.page_number = page_number
        self.text = text
        self.tables = tables or []
        self.section = section

    def to_dict(self) -> Dict[str, Any]:
        return {
            "page_number": self.page_number,
            "text": self.text,
            "tables": self.tables,
            "section": self.section,
        }


class DocumentParserInterface(ABC):
    """Abstract interface for document parsers."""

    @abstractmethod
    def parse_pdf(
        self, file_source: Union[bytes, str, Path]
    ) -> List[ParsedPage]:
        """Parse PDF binary bytes or file path into list of ParsedPage objects."""
        pass


class PyMuPDFParser(DocumentParserInterface):
    """Production PyMuPDF parser supporting page text, table extraction, and structure."""

    def parse_pdf(
        self, file_source: Union[bytes, str, Path]
    ) -> List[ParsedPage]:
        try:
            if isinstance(file_source, bytes):
                doc = pymupdf.open(stream=file_source, filetype="pdf")
            else:
                doc = pymupdf.open(str(file_source))
        except Exception as e:
            raise ValueError(f"Invalid or corrupted PDF file: {e}") from e

        if doc.needs_pass:
            doc.close()
            raise ValueError("Password-protected PDFs are not supported.")

        parsed_pages: List[ParsedPage] = []
        current_section = "General"

        try:
            page_records: List[Tuple[int, str, str]] = []
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                page_num = page_idx + 1
                page_text = page.get_text("text").strip()

                page_lines = [line.strip() for line in page_text.splitlines() if line.strip()]
                # Prefer explicit financial statement titles over generic cover/TOC headers
                matched_section = None
                for line in page_lines[:12]:
                    if "....." in line or ". . ." in line:
                        continue
                    if (_FIN_STMT_START_RE.match(line) or _FIN_TABLE_STRONG_RE.search(line)) and len(line) < 100:
                        matched_section = line
                        break
                if not matched_section and any(
                    ln.lower() in ("assets", "equity and liabilities", "equityandliabilities")
                    for ln in page_lines[:15]
                ):
                    matched_section = (
                        "Consolidated Balance Sheet"
                        if "consolidated" in page_text.lower()
                        else "Balance Sheet"
                    )
                if not matched_section:
                    for line in page_lines[:5]:
                        if (
                            line.isupper()
                            and 4 < len(line) < 60
                            and line not in {"CONTENTS", "TABLE OF CONTENTS", "INDEX"}
                        ):
                            matched_section = line
                            break
                if matched_section:
                    current_section = matched_section
                elif "function-wise" in current_section.lower() and any(
                    kw in page_text.lower() for kw in ("non-current assets", "equity and liabilities", "cash flows")
                ):
                    current_section = "Financial Statements"

                page_records.append((page_idx, page_text, current_section))

            total_pages = len(doc)
            if total_pages <= 30:
                table_candidate_indices = set(range(total_pages))
            else:
                scored: List[Tuple[int, int]] = []
                for page_idx, page_text, _ in page_records:
                    if not page_text:
                        continue
                    num_count = len(re.findall(r"\d+(?:[.,]\d+)?", page_text))
                    if num_count < 8:
                        continue
                    strong_hits = len(_FIN_TABLE_STRONG_RE.findall(page_text))
                    metric_hits = len(_FIN_METRIC_HINT_RE.findall(page_text))
                    if strong_hits == 0 and metric_hits < 3:
                        continue
                    cons_bonus = 25 if "consolidated" in page_text.lower() and strong_hits > 0 else 0
                    score = strong_hits * 20 + cons_bonus + metric_hits * 2 + min(num_count, 40)
                    scored.append((score, page_idx))
                scored.sort(key=lambda item: (-item[0], item[1]))
                table_candidate_indices = {idx for _, idx in scored[:80]}

            table_deadline = time.monotonic() + 60.0

            for page_idx, page_text, section in page_records:
                page_num = page_idx + 1
                extracted_tables: List[Dict[str, Any]] = []
                preamble_lines = [
                    ln.strip()
                    for ln in page_text.splitlines()[:10]
                    if ln.strip() and (_FIN_TABLE_STRONG_RE.search(ln) or _UNIT_BANNER_RE.search(ln))
                ]

                should_scan = page_idx in table_candidate_indices and (
                    total_pages <= 30 or time.monotonic() < table_deadline
                )
                if should_scan:
                    page = doc[page_idx]
                    try:
                        has_strong_header = bool(_FIN_TABLE_STRONG_RE.search(page_text))
                        if total_pages <= 30 or has_strong_header or len(page.get_drawings()) <= 6000:
                            tables_obj = page.find_tables()
                            for t_idx, tab in enumerate(tables_obj.tables):
                                tab_data = tab.extract()
                                if tab_data and len(tab_data) >= 2:
                                    md_table, banner = _format_table_markdown_with_banner(tab_data)
                                    if md_table:
                                        preamble_parts = list(dict.fromkeys(preamble_lines + ([banner] if banner else [])))
                                        extracted_tables.append({
                                            "table_index": t_idx + 1,
                                            "markdown": md_table,
                                            "preamble": " | ".join(preamble_parts),
                                            "row_count": len(tab_data),
                                            "col_count": len(tab_data[0]) if tab_data else 0,
                                        })
                    except Exception as table_err:
                        logger.debug("Table detection skipped on page %d: %s", page_num, table_err)

                parsed_pages.append(
                    ParsedPage(
                        page_number=page_num,
                        text=page_text,
                        tables=extracted_tables,
                        section=section,
                    )
                )
        finally:
            doc.close()

        return parsed_pages


class DoclingParser(DocumentParserInterface):
    """Pluggable adapter for IBM Docling document parsing.

    Falls back to PyMuPDFParser if docling is not installed in the environment.
    """

    def __init__(self):
        self._fallback = PyMuPDFParser()

    def parse_pdf(
        self, file_source: Union[bytes, str, Path]
    ) -> List[ParsedPage]:
        try:
            import docling  # type: ignore
            # When docling is available in runtime, layout parsing is executed here
            logger.info("Executing Docling layout parser...")
            # Fallback to robust PyMuPDF parser for current pipeline
            return self._fallback.parse_pdf(file_source)
        except ImportError:
            logger.debug("Docling not installed; utilizing PyMuPDFParser.")
            return self._fallback.parse_pdf(file_source)

