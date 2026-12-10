"""Unit tests for MetricExtractor and ExtractionAgentService."""

import unittest
from decimal import Decimal
from app.agents.extraction_agent.extractor import MetricExtractor
from app.agents.extraction_agent.service import ExtractionAgentService
from app.infrastructure.database import SQLiteRepository
from app.infrastructure.llm import MockLLMProvider
import tempfile
from pathlib import Path


class TestMetricExtractor(unittest.TestCase):
    """Test suite for extracting financial statements and ratios from table chunks."""

    def setUp(self):
        self.mock_llm = MockLLMProvider()
        self.extractor = MetricExtractor(llm_provider=self.mock_llm)

    def test_extract_from_table_chunk(self):
        table_markdown = (
            "### Financial Table (Page 1)\n"
            "| Particulars | 2025 | 2024 |\n"
            "| --- | --- | --- |\n"
            "| Total Revenue | 14,300 | 11,800 |\n"
            "| Cost of revenue | 4,550 | 3,900 |\n"
            "| Gross profit | 9,750 | 7,900 |\n"
            "| Operating income | 1,600 | 1,150 |\n"
            "| Net income | 1,184 | 832 |\n"
            "| Total current assets | 7,950 | 6,620 |\n"
            "| Total current liabilities | 5,000 | 4,210 |\n"
            "| Long-term debt | 2,500 | 2,500 |\n"
            "| Total stockholders equity | 9,900 | 8,660 |\n"
            "| Operating cash flow | 3,150 | 2,800 |\n"
            "| Capital expenditures | 1,400 | 1,200 |\n"
        )
        sample_chunk = {
            "chunk_id": "doc-test-1",
            "document_id": "doc-test",
            "filename": "annual_report.pdf",
            "page_number": 1,
            "is_table": True,
            "text": table_markdown,
        }

        financials = self.extractor.extract_from_chunks(
            document_id="doc-test",
            filename="annual_report.pdf",
            chunks=[sample_chunk],
            company_name="Acme Corp",
        )

        self.assertEqual(financials.document_id, "doc-test")
        self.assertEqual(financials.company_name, "Acme Corp")

        # Verify core statement metrics
        self.assertIn("REVENUE", financials.income_statement)
        self.assertEqual(financials.income_statement["REVENUE"].value, Decimal("14300"))
        self.assertEqual(financials.income_statement["REVENUE"].citation.page_number, 1)

        self.assertIn("GROSS_PROFIT", financials.income_statement)
        self.assertEqual(financials.income_statement["GROSS_PROFIT"].value, Decimal("9750"))

        self.assertIn("NET_INCOME", financials.income_statement)
        self.assertEqual(financials.income_statement["NET_INCOME"].value, Decimal("1184"))

        self.assertIn("CURRENT_ASSETS", financials.balance_sheet)
        self.assertEqual(financials.balance_sheet["CURRENT_ASSETS"].value, Decimal("7950"))

        self.assertIn("TOTAL_DEBT", financials.balance_sheet)
        self.assertEqual(financials.balance_sheet["TOTAL_DEBT"].value, Decimal("2500"))

        # Verify deterministic calculated ratios
        self.assertIn("GROSS_MARGIN", financials.ratios)
        self.assertEqual(financials.ratios["GROSS_MARGIN"].value, Decimal("68.18"))
        self.assertTrue(financials.ratios["GROSS_MARGIN"].is_calculated)

        self.assertIn("CURRENT_RATIO", financials.ratios)
        self.assertEqual(financials.ratios["CURRENT_RATIO"].value, Decimal("1.59"))

        self.assertIn("FREE_CASH_FLOW", financials.ratios)
        self.assertEqual(financials.ratios["FREE_CASH_FLOW"].value, Decimal("1750.00"))

    def test_units_ratios_and_note_column_skip(self):
        from app.infrastructure.document_processing.chunker import StructureAwareChunker

        table_markdown = (
            "### Consolidated Balance Sheet (In USD Millions)\n"
            "| Particulars | Note | 2025 | 2024 |\n"
            "| --- | --- | --- | --- |\n"
            "| Total Revenue | 12 | 50,000 | 42,000 |\n"
            "| Gross profit | 13 | 30,000 | 25,000 |\n"
            "| Long-term debt | 14 | 10,000 | 11,000 |\n"
            "| Total stockholders equity | 15 | 20,000 | 18,000 |\n"
            "| Operating cash flow | 16 | 15,000 | 12,000 |\n"
            "| Capital expenditures | 17 | 3,000 | 2,500 |\n"
        )
        chunk = {
            "chunk_id": "doc-usd-1",
            "document_id": "doc-usd",
            "filename": "us_10k.pdf",
            "page_number": 32,
            "is_table": True,
            "text": table_markdown,
        }
        financials = self.extractor.extract_from_chunks(
            document_id="doc-usd",
            filename="us_10k.pdf",
            chunks=[chunk],
            company_name="Global Inc.",
        )

        self.assertEqual(financials.income_statement["REVENUE"].value, Decimal("50000"))
        self.assertEqual(financials.income_statement["REVENUE"].currency, "USD")
        self.assertEqual(financials.income_statement["REVENUE"].unit, "MILLIONS")
        self.assertEqual(financials.ratios["GROSS_MARGIN"].currency, "PERCENT")
        self.assertEqual(financials.ratios["DEBT_TO_EQUITY"].currency, "RATIO")
        self.assertEqual(financials.ratios["FREE_CASH_FLOW"].currency, "USD")
        self.assertEqual(financials.ratios["FREE_CASH_FLOW"].unit, "MILLIONS")

        # Verify large Markdown tables split preserving column headers
        chunker = StructureAwareChunker(target_tokens=150)
        rows = "\n".join(f"| Revenue Line {i} | {1000 + i} |" for i in range(80))
        split_chunks = chunker._split_table_markdown(
            f"| Particulars | 2025 |\n| --- | --- |\n{rows}",
            "### Income Statement — Financial Table (Page 32)",
        )
        self.assertGreater(len(split_chunks), 1)
        for part in split_chunks:
            self.assertIn("| Particulars | 2025 |", part)

    def test_ascending_years_delta_rejection_cross_unit_and_evidence(self):
        from app.orchestration.evidence import value_present_on_page

        # Table with ascending years (2024 | 2025) + % Change column + narrative delta line
        income_table = {
            "chunk_id": "c-inc",
            "document_id": "doc-adv",
            "filename": "global_10k.pdf",
            "page_number": 40,
            "is_table": True,
            "text": (
                "### Consolidated Statements of Operations (In USD Millions)\n"
                "| Particulars | 2024 | 2025 | % Change |\n"
                "| --- | --- | --- | --- |\n"
                "| Total Revenue | 245,122 | 281,724 | 15% |\n"
                "| Operating income | 109,433 | 128,528 | 17% |\n"
            ),
        }
        narrative_delta = {
            "chunk_id": "c-nar",
            "document_id": "doc-adv",
            "filename": "global_10k.pdf",
            "page_number": 12,
            "is_table": False,
            "text": (
                "Revenue increased $19.1 billion or 15% driven by cloud.\n"
                "Total Debt $50.0 billion\n"
            ),
        }
        balance_table = {
            "chunk_id": "c-bs",
            "document_id": "doc-adv",
            "filename": "global_10k.pdf",
            "page_number": 52,
            "is_table": True,
            "text": (
                "### Balance Sheet (In USD Millions)\n"
                "| Particulars | 2024 | 2025 |\n"
                "| --- | --- | --- |\n"
                "| Total stockholders equity | 180,000 | 200,000 |\n"
            ),
        }
        fin = self.extractor.extract_from_chunks(
            document_id="doc-adv",
            filename="global_10k.pdf",
            chunks=[narrative_delta, income_table, balance_table],
            company_name="Global Corp",
        )
        # Picked 2025 column from ascending table, ignored $19.1 billion growth sentence
        self.assertEqual(fin.income_statement["REVENUE"].value, Decimal("281724"))
        self.assertEqual(fin.fiscal_year, 2025)
        # Cross-unit normalization: $50.0 billion / $200,000 million = 0.25x (not 0.00x)
        self.assertEqual(fin.balance_sheet["TOTAL_DEBT"].unit, "BILLIONS")
        self.assertEqual(fin.ratios["DEBT_TO_EQUITY"].value, Decimal("0.25"))
        # Ratio citation comes from Balance Sheet page 52 (not Income Statement page 40)
        self.assertIn(fin.ratios["DEBT_TO_EQUITY"].citation.page_number, (12, 52))
        # Evidence validator preserves whitespace boundaries across columns ("2024 14,300")
        self.assertTrue(value_present_on_page(Decimal("14300"), "| Total Revenue | 2024 14,300 |"))
        self.assertFalse(value_present_on_page(Decimal("14300"), "| Total Revenue | 143,000 |"))

    def test_pymupdf_collapsed_labels_detached_commas_and_product_guard(self):
        # Simulates real MSFT / Infosys PyMuPDF output quirks
        prose_noise = {
            "chunk_id": "c-noise",
            "document_id": "doc-real",
            "filename": "real_filing.pdf",
            "page_number": 5,
            "is_table": False,
            "text": "Revenue from Microsoft 365 Commercial cloud grew fast.\n",
        }
        sec_multiline = {
            "chunk_id": "c-sec-txt",
            "document_id": "doc-real",
            "filename": "real_filing.pdf",
            "page_number": 49,
            "is_table": False,
            "text": (
                "INCOME STATEMENTS\n"
                "(In millions)\n"
                "Total revenue\n"
                "281,724 245,122\n"
                "Total cost of revenue\n"
                "87,831 74,114\n"
                "Net income\n"
                "$\n"
                "101,832\n"
            ),
        }
        pymupdf_table = {
            "chunk_id": "c-tbl",
            "document_id": "doc-real",
            "filename": "real_filing.pdf",
            "page_number": 51,
            "is_table": True,
            "text": (
                "### Balance Sheets — Financial Table (Page 51)\n"
                "(In millions)\n"
                "| Particulars | 2025 | 2024 |\n"
                "| --- | --- | --- |\n"
                "| Totalassets | $ | 619003 , |\n"
                "| Totalliabilities | | 275524 , |\n"
                "| Totalstockholders’equity | | 343479 , |\n"
                "| Totalequityandliabilities | $ | 619003 , |\n"
            ),
        }
        fin = self.extractor.extract_from_chunks(
            document_id="doc-real",
            filename="real_filing.pdf",
            chunks=[prose_noise, sec_multiline, pymupdf_table],
            company_name="Real Corp",
        )
        self.assertEqual(fin.income_statement["REVENUE"].value, Decimal("281724"))
        self.assertEqual(fin.income_statement["NET_INCOME"].value, Decimal("101832"))
        self.assertEqual(fin.balance_sheet["TOTAL_ASSETS"].value, Decimal("619003"))
        self.assertEqual(fin.balance_sheet["TOTAL_LIABILITIES"].value, Decimal("275524"))
        self.assertEqual(fin.balance_sheet["SHAREHOLDERS_EQUITY"].value, Decimal("343479"))
        self.assertEqual(fin.ratios["GROSS_MARGIN"].value, Decimal("68.82"))

    def test_consolidated_preferred_over_standalone_and_multiscope_table(self):
        # Standalone pages come earlier (p.73 multi-scope + p.194-196 Standalone),
        # Consolidated statements come later (p.274-276) -> Consolidated must win.
        multi_scope = {
            "chunk_id": "c-p73",
            "document_id": "doc-infy",
            "filename": "infosys-ar-25.pdf",
            "page_number": 73,
            "is_table": True,
            "text": (
                "### REF:IL/2025-26/001 — Financial Table (Page 73)\n"
                "| Particulars |  | Standalone |  |  | Consolidated |  |\n"
                "| --- | --- | --- | --- | --- | --- | --- |\n"
                "|  | 2025 | 2024 | %change | 2025 | 2024 | %change |\n"
                "| Revenue | 136592 , , | 128933 , , | 5.9 | 162990 , , | 153670 , , | 6.1 |\n"
            ),
        }
        standalone_pnl = {
            "chunk_id": "c-p196",
            "document_id": "doc-infy",
            "filename": "infosys-ar-25.pdf",
            "page_number": 196,
            "is_table": True,
            "text": (
                "### Statement of Profit and Loss — Financial Table (Page 196)\n"
                "(In ₹ crore)\n"
                "| Particulars | 2025 | 2024 |\n"
                "| --- | --- | --- |\n"
                "| Revenuefromoperations | 136592 , | 128933 , |\n"
                "| Profitfortheyear | 25568 , | 27234 , |\n"
            ),
        }
        consolidated_bs = {
            "chunk_id": "c-p275",
            "document_id": "doc-infy",
            "filename": "infosys-ar-25.pdf",
            "page_number": 275,
            "is_table": True,
            "text": (
                "### Consolidated Balance Sheet — Financial Table (Page 275)\n"
                "(In ₹ crore)\n"
                "| Particulars | 2025 | 2024 |\n"
                "| --- | --- | --- |\n"
                "| Totalassets | 148000 , | 137000 , |\n"
                "| Totalequity | 96203 , | 88461 , |\n"
            ),
        }
        consolidated_pnl = {
            "chunk_id": "c-p276",
            "document_id": "doc-infy",
            "filename": "infosys-ar-25.pdf",
            "page_number": 276,
            "is_table": True,
            "text": (
                "### Consolidated Statement of Profit and Loss — Financial Table (Page 276)\n"
                "(In ₹ crore)\n"
                "| Particulars | 2025 | 2024 |\n"
                "| --- | --- | --- |\n"
                "| Revenuefromoperations | 162990 , | 153670 , |\n"
                "| Profitfortheyear | 26713 , | 26233 , |\n"
            ),
        }
        fin = self.extractor.extract_from_chunks(
            document_id="doc-infy",
            filename="infosys-ar-25.pdf",
            chunks=[multi_scope, standalone_pnl, consolidated_bs, consolidated_pnl],
            company_name="Infosys Limited",
        )
        self.assertTrue(fin.is_consolidated)
        self.assertEqual(fin.income_statement["REVENUE"].value, Decimal("162990"))
        self.assertTrue(fin.income_statement["REVENUE"].is_consolidated)
        self.assertEqual(fin.income_statement["NET_INCOME"].value, Decimal("26713"))
        self.assertEqual(fin.balance_sheet["SHAREHOLDERS_EQUITY"].value, Decimal("96203"))

    def test_blocks_mda_deltas_product_names_and_handles_stacked_operating_income(self):
        from app.orchestration.evidence import value_present_on_page

        mda = {
            "chunk_id": "c-mda",
            "document_id": "doc-msft",
            "filename": "MSFT_FY25q4_10K.pdf",
            "page_number": 37,
            "is_table": False,
            "text": (
                "Operating income increased $19.1 billion or 17% with growth across segments.\n"
                "Cost of revenue increased $13.7 billion or 19% driven by cloud.\n"
                "Operating expenses increased $3.8 billion or 6% driven by AI engineering.\n"
                "Revenue from Dynamics 365 and Microsoft 365 grew 15%.\n"
            ),
        }
        item8_inc = {
            "chunk_id": "c-item8",
            "document_id": "doc-msft",
            "filename": "MSFT_FY25q4_10K.pdf",
            "page_number": 49,
            "is_table": True,
            "text": (
                "### ITEM 8 INCOME STATEMENTS — Financial Table (Page 49)\n"
                "(In millions, except per share amounts)\n"
                "| Year Ended June 30 , |  | 2025 2024 | 2023 |\n"
                "| --- | --- | --- | --- |\n"
                "| Totalrevenue |  | 281724 245122 , , | 211915 , |\n"
                "| Totalcostofrevenue |  | 87831 74114 , , | 65863 , |\n"
                "| Operatingincome Otherincome(expense) net , |  | 128528 109433 (4, (1, 901) 646 ) , , | 88523 , 788 |\n"
                "| Netincome | $ | 101832 $ 88136 $ , , | 72361 , |\n"
            ),
        }
        fin = self.extractor.extract_from_chunks(
            document_id="doc-msft",
            filename="MSFT_FY25q4_10K.pdf",
            chunks=[mda, item8_inc],
            company_name="Microsoft Corporation",
        )
        self.assertEqual(fin.income_statement["REVENUE"].value, Decimal("281724"))
        self.assertEqual(fin.income_statement["COGS"].value, Decimal("87831"))
        self.assertEqual(fin.income_statement["OPERATING_INCOME"].value, Decimal("128528"))
        self.assertEqual(fin.income_statement["NET_INCOME"].value, Decimal("101832"))
        self.assertEqual(fin.ratios["OPERATING_MARGIN"].value, Decimal("45.62"))
        self.assertNotIn("OPERATING_EXPENSES", fin.income_statement)
        self.assertTrue(value_present_on_page(Decimal("-64551"), "Additions to property and equipment (64,551)"))

    def test_extracts_slash_negative_net_loss_ocf_interest_and_inline_capex(self):
        p1 = {
            "chunk_id": "aeth-1",
            "document_id": "doc-aeth",
            "filename": "aetherion.pdf",
            "page_number": 1,
            "is_table": True,
            "text": (
                "### Consolidated Statements of Operations — Financial Table (Page 1)\n"
                "(In USD millions)\n"
                "| Particulars(inUSDmillions) | FY2025 | FY2024 |\n"
                "| --- | --- | --- |\n"
                "| Revenuefromoperations | 1160 , | 1480 , |\n"
                "| Operatingincome/(loss) | (68) | 204 |\n"
                "| Interestexpense | 118 | 64 |\n"
                "| Profit/(loss)beforetax | (186) | 140 |\n"
                "| Netincome/(loss) | (198) | 109 |\n"
            ),
        }
        p2 = {
            "chunk_id": "aeth-2",
            "document_id": "doc-aeth",
            "filename": "aetherion.pdf",
            "page_number": 2,
            "is_table": True,
            "text": (
                "### Consolidated Balance Sheet — Financial Table (Page 2)\n"
                "(In USD millions)\n"
                "| Particulars(inUSDmillions) | FY2025 | FY2024 |\n"
                "| --- | --- | --- |\n"
                "| Totalshareholders'equity | 180 | 840 |\n"
                "| Netcashprovidedby/(usedin)operatingactivities | (92) | 164 |\n"
                "| Netcashusedininvestingactivities(capitalexpenditures:USD88million) | (115) | (140) |\n"
            ),
        }
        fin = self.extractor.extract_from_chunks(
            document_id="doc-aeth",
            filename="aetherion.pdf",
            chunks=[p1, p2],
            company_name="Aetherion Global Technologies Inc.",
        )
        self.assertEqual(fin.income_statement["OPERATING_INCOME"].value, Decimal("-68"))
        self.assertEqual(fin.income_statement["INTEREST_EXPENSE"].value, Decimal("118"))
        self.assertEqual(fin.income_statement["NET_INCOME"].value, Decimal("-198"))
        self.assertEqual(fin.cash_flow["OPERATING_CASH_FLOW"].value, Decimal("-92"))
        self.assertEqual(fin.cash_flow["CAPITAL_EXPENDITURE"].value, Decimal("88"))
        self.assertEqual(fin.ratios["FREE_CASH_FLOW"].value, Decimal("-180.00"))
        self.assertEqual(fin.ratios["NET_PROFIT_MARGIN"].value, Decimal("-17.07"))


class TestExtractionAgentService(unittest.TestCase):
    """Integration test suite for ExtractionAgentService with repository persistence."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_extract.db"
        self.repo = SQLiteRepository(db_path=str(self.db_path))
        self.mock_llm = MockLLMProvider()
        self.extractor = MetricExtractor(llm_provider=self.mock_llm)
        self.service = ExtractionAgentService(
            repository=self.repo,
            extractor=self.extractor,
        )

    def tearDown(self):
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def test_service_extraction_and_persistence(self):
        # Create owned workspace & document record first
        ws = self.repo.create_user_workspace(user_id="user-ext-1", name="Extraction WS")
        doc_data = {
            "document_id": "doc-extract-101",
            "workspace_id": ws["workspace_id"],
            "user_id": "user-ext-1",
            "sha256": "aabbcc11223344556677889900aabbcc11223344556677889900aabbcc112233",
            "filename": "tech_10k.pdf",
            "stored_filename": "tech_10k.pdf",
            "total_pages": 5,
            "chunk_count": 10,
            "indexed": 1,
        }
        self.repo.create_document(doc_data)

        table_markdown = (
            "| Particulars | 2025 |\n"
            "| --- | --- |\n"
            "| Revenue from operations | 25,000 |\n"
            "| Profit for the period | 4,500 |\n"
            "| Total current assets | 12,000 |\n"
            "| Total current liabilities | 6,000 |\n"
        )
        sample_chunk = {
            "chunk_id": "c-1",
            "document_id": "doc-extract-101",
            "filename": "tech_10k.pdf",
            "page_number": 2,
            "is_table": True,
            "text": table_markdown,
        }

        financials = self.service.extract_document_financials(
            document_id="doc-extract-101",
            user_id="user-ext-1",
            chunks=[sample_chunk],
        )

        self.assertIsNotNone(financials)
        self.assertIn("REVENUE", financials.income_statement)

        # Check repository persistence
        stored = self.service.get_extracted_financials("doc-extract-101")
        self.assertIsNotNone(stored)
        self.assertGreater(stored["total_metrics"], 0)
        self.assertIn("REVENUE", stored["metrics"])
        self.assertEqual(stored["metrics"]["REVENUE"]["numeric_value"], "25000")


if __name__ == "__main__":
    unittest.main()

