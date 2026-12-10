"""Milestone 3 & 4 agent tests: Research, Comparison, and 5-Section Report."""

import tempfile
import unittest
from pathlib import Path

from app.agents.comparison_agent import ComparisonAgentService
from app.agents.document_agent import DocumentAgentService
from app.agents.report_agent import ReportAgentService
from app.agents.research_agent import ResearchAgentService
from app.infrastructure.database import SQLiteRepository
from app.infrastructure.document_processing.seed_generator import generate_seed_pdf_files
from app.infrastructure.storage import LocalFileStorage
from app.infrastructure.vector_store import ChromaVectorStore
from app.orchestration.workflow import MultiAgentWorkflowOrchestrator

USER_ID = "user-m3-test"
DOCS = {
    "acme": "acme_cloud_technologies_sec_10k_fy25.pdf",
    "infosys": "infosys_annual_report_fy24.pdf",
    "zenith": "zenith_energy_earnings_call_q4_fy25.pdf",
}


class TestMilestone3Agents(unittest.TestCase):
    """Uses isolated synthetic seed filings processed through the M2 pipeline."""

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(cls.temp_dir.name)
        cls.seed_dir = tmp / "seed_docs"
        generate_seed_pdf_files(cls.seed_dir)

        cls.repo = SQLiteRepository(db_path=str(tmp / "m3.db"))
        cls.storage = LocalFileStorage(upload_dir=str(tmp / "uploads"))
        cls.vector = ChromaVectorStore(persist_dir=str(tmp / "chroma"), collection_name="test_m3_agents")

        import app.infrastructure.database.repository as repo_module
        import app.infrastructure.storage as storage_module
        import app.infrastructure.vector_store.factory as vs_factory

        cls._orig_repo = repo_module._repository_instance
        cls._orig_storage = storage_module._storage_instance
        cls._orig_vs = vs_factory._vector_store_instance
        repo_module._repository_instance = cls.repo
        storage_module._storage_instance = cls.storage
        vs_factory._vector_store_instance = cls.vector

        ws = cls.repo.get_or_create_default_workspace(USER_ID)
        cls.workspace_id = ws["workspace_id"]
        session = cls.repo.create_user_session(
            workspace_id=cls.workspace_id,
            user_id=USER_ID,
            title="M3 Research Session",
            description="Session context tests",
        )
        cls.session_id = session["session_id"]

        doc_service = DocumentAgentService(
            repository=cls.repo,
            storage=cls.storage,
            vector_store=cls.vector,
        )
        cls.doc_ids = {}
        for key, filename in DOCS.items():
            path = cls.seed_dir / filename
            upload = doc_service.process_pdf_upload(
                file_bytes=path.read_bytes(),
                filename=filename,
                workspace_id=cls.workspace_id,
                session_id=cls.session_id,
                user_id=USER_ID,
            )
            state = MultiAgentWorkflowOrchestrator.run_pipeline(
                document_id=upload.document_id,
                filename=filename,
                workspace_id=cls.workspace_id,
                session_id=cls.session_id,
                user_id=USER_ID,
            )
            if state.is_failed:
                raise AssertionError(f"Seed ingestion failed for {filename}: {state.errors}")
            cls.doc_ids[key] = upload.document_id

    @classmethod
    def tearDownClass(cls):
        import app.infrastructure.database.repository as repo_module
        import app.infrastructure.storage as storage_module
        import app.infrastructure.vector_store.factory as vs_factory

        repo_module._repository_instance = cls._orig_repo
        storage_module._storage_instance = cls._orig_storage
        vs_factory._vector_store_instance = cls._orig_vs
        cls.temp_dir.cleanup()

    def setUp(self):
        self.research = ResearchAgentService()
        self.comparison = ComparisonAgentService()
        self.report = ReportAgentService()

    # ------------------------------------------------------------------
    # Research Agent
    # ------------------------------------------------------------------

    def test_multi_metric_question_returns_grounded_values(self):
        answer = self.research.answer_question(
            "What was the revenue and net income of Acme Cloud Technologies?",
            document_ids=[self.doc_ids["acme"]],
            user_id=USER_ID,
        )
        self.assertIn("14,300", answer.answer)
        self.assertIn("1,184", answer.answer)
        self.assertTrue(any("REVENUE" in c.metric_name for c in answer.citations if c.metric_name))
        self.assertTrue(any(c.metric_name == "NET_INCOME" for c in answer.citations))
        self.assertTrue(all(c.page_number >= 1 for c in answer.citations))
        self.assertGreaterEqual(len(answer.steps), 4)

    def test_summary_question_covers_multiple_sections(self):
        answer = self.research.answer_question(
            "Summarize the financial performance of Infosys based on its annual report.",
            document_ids=[self.doc_ids["infosys"]],
            user_id=USER_ID,
        )
        self.assertIn("153,670", answer.answer)
        self.assertTrue(any("TOTAL_ASSETS" == c.metric_name for c in answer.citations))
        self.assertTrue(any(c.page_number == 2 for c in answer.citations))

    def test_unavailable_information_is_reported_not_invented(self):
        answer = self.research.answer_question(
            "What was the EBITDA of Acme Cloud Technologies?",
            document_ids=[self.doc_ids["acme"]],
            user_id=USER_ID,
        )
        self.assertTrue(
            any("EBITDA" in item for item in answer.unavailable_information),
            answer.unavailable_information,
        )
        self.assertNotIn("Invented", answer.answer)

    def test_risk_question_uses_recorded_findings(self):
        answer = self.research.answer_question(
            "What are the major financial risks?",
            document_ids=[self.doc_ids["acme"]],
            user_id=USER_ID,
        )
        self.assertTrue(answer.answer)
        self.assertTrue(
            any("no evidence-backed red flag" in line.lower() for line in answer.analytical_conclusions)
        )

    def test_interactive_chat_uses_injected_non_mock_llm_with_fallback(self):
        from unittest.mock import MagicMock
        from app.infrastructure.llm import LLMProviderInterface, LLMResponse

        fake_llm = MagicMock(spec=LLMProviderInterface)
        fake_llm.model = "gemini-4-hydrogen"
        fake_llm.generate.return_value = LLMResponse(
            content='{"answer": "Synthesized revenue was USD 14,300 million (acme_cloud_technologies_sec_10k_fy25.pdf, p. 1)."}'
        )
        chat_agent = ResearchAgentService(llm_provider=fake_llm)
        answer = chat_agent.answer_question(
            "What was Acme Cloud Technologies revenue?",
            document_ids=[self.doc_ids["acme"]],
            user_id=USER_ID,
        )
        fake_llm.generate.assert_called_once()
        self.assertIn("Synthesized revenue was USD 14,300 million", answer.answer)
        self.assertTrue(any(s.title == "Interactive Gemini synthesis" for s in answer.steps))

        failing_llm = MagicMock(spec=LLMProviderInterface)
        failing_llm.generate.side_effect = RuntimeError("503 unavailable")
        fallback_agent = ResearchAgentService(llm_provider=failing_llm)
        fallback_answer = fallback_agent.answer_question(
            "What was Acme Cloud Technologies revenue?",
            document_ids=[self.doc_ids["acme"]],
            user_id=USER_ID,
        )
        self.assertIn("14,300", fallback_answer.answer)

    def test_follow_up_uses_session_context(self):
        self.research.clear_history(self.session_id)
        self.research.answer_question(
            "What was the revenue of Zenith Energy?",
            document_ids=[self.doc_ids["zenith"]],
            session_id=self.session_id,
            user_id=USER_ID,
        )
        answer = self.research.answer_question(
            "How did it change compared with the prior year?",
            document_ids=[self.doc_ids["zenith"]],
            session_id=self.session_id,
            user_id=USER_ID,
        )
        self.assertTrue(answer.context_used)
        self.assertIn("Zenith", answer.context_used[0])
        history = self.research.get_history(self.session_id)
        self.assertEqual(len(history), 4)
        roles = [m["role"] for m in history]
        self.assertEqual(roles, ["user", "assistant", "user", "assistant"])
        self.assertTrue(history[1]["citations"])

    # ------------------------------------------------------------------
    # Comparison Agent
    # ------------------------------------------------------------------

    def test_comparison_same_currency(self):
        result = self.comparison.compare_documents(
            [self.doc_ids["acme"], self.doc_ids["zenith"]],
        )
        self.assertEqual(len(result.companies), 2)
        acme = next(c for c in result.companies if "Acme" in c.company_name)
        revenue = next(m for m in acme.metrics if m.metric_name == "REVENUE")
        self.assertEqual(str(revenue.value), "14300.00")
        self.assertEqual(str(revenue.normalized_value), "14300.00")
        self.assertEqual(revenue.page_number, 1)
        self.assertIn("highest", result.summary.lower())
        self.assertFalse(any("different currencies" in w for w in result.warnings))

    def test_comparison_cross_currency_warns_and_does_not_rank(self):
        result = self.comparison.compare_documents(
            [self.doc_ids["acme"], self.doc_ids["infosys"]],
        )
        self.assertTrue(any("different currencies" in w for w in result.warnings))
        self.assertTrue(any("Cross-currency" in limitation for limitation in result.limitations))
        self.assertNotIn("highest", result.summary.lower())

    def test_comparison_marks_missing_metrics(self):
        result = self.comparison.compare_documents(
            [self.doc_ids["acme"], self.doc_ids["zenith"]],
            metrics=["REVENUE", "TOTAL_LIABILITIES"],
        )
        zenith = next(c for c in result.companies if "Zenith" in c.company_name)
        liabilities = next(m for m in zenith.metrics if m.metric_name == "TOTAL_LIABILITIES")
        self.assertIsNone(liabilities.value)
        self.assertIn("TOTAL_LIABILITIES", zenith.missing_metrics)
        self.assertIn("Not found", liabilities.note)

    def test_comparison_derives_totals_ratios_and_aliases(self):
        from decimal import Decimal
        # Simulate document with split balance sheet liabilities/assets and alias keys
        self.repo.create_document({
            "document_id": "m3-doc-alias",
            "workspace_id": self.workspace_id,
            "user_id": USER_ID,
            "sha256": "m3-alias-doc-hash",
            "filename": "alias_corp.pdf",
            "stored_filename": "alias_corp.pdf",
            "storage_path": "",
            "total_pages": 10,
            "metadata": {"company_name": "Alias Corp", "fiscal_year": 2025, "currency": "INR", "unit": "CRORES"},
        })
        self.repo.store_financial_metrics("m3-doc-alias", [
            {
                "metric_name": "REVENUE_FROM_OPERATIONS",
                "numeric_value": "1000",
                "currency": "INR",
                "unit": "CRORES",
                "fiscal_year": 2025,
                "is_calculated": False,
                "citation": {"document_id": "m3-doc-alias", "page_number": 3, "exact_quote": "Revenue from operations: 1,000"},
            },
            {
                "metric_name": "OPERATING_INCOME",
                "numeric_value": "200",
                "currency": "INR",
                "unit": "CRORES",
                "fiscal_year": 2025,
                "is_calculated": False,
                "citation": {"document_id": "m3-doc-alias", "page_number": 3, "exact_quote": "Operating profit: 200"},
            },
            {
                "metric_name": "CURRENT_ASSETS",
                "numeric_value": "300",
                "currency": "INR",
                "unit": "CRORES",
                "fiscal_year": 2025,
                "is_calculated": False,
                "citation": {"document_id": "m3-doc-alias", "page_number": 4, "exact_quote": "Current assets: 300"},
            },
            {
                "metric_name": "CURRENT_LIABILITIES",
                "numeric_value": "150",
                "currency": "INR",
                "unit": "CRORES",
                "fiscal_year": 2025,
                "is_calculated": False,
                "citation": {"document_id": "m3-doc-alias", "page_number": 4, "exact_quote": "Current liabilities: 150"},
            },
            {
                "metric_name": "NON_CURRENT_LIABILITIES",
                "numeric_value": "50",
                "currency": "INR",
                "unit": "CRORES",
                "fiscal_year": 2025,
                "is_calculated": False,
                "citation": {"document_id": "m3-doc-alias", "page_number": 4, "exact_quote": "Non-current liabilities: 50"},
            },
        ])
        result = self.comparison.compare_documents([self.doc_ids["infosys"], "m3-doc-alias"])
        alias_co = next(c for c in result.companies if c.document_id == "m3-doc-alias")
        by_name = {m.metric_name: m for m in alias_co.metrics}
        self.assertEqual(by_name["REVENUE"].value, Decimal("1000"))
        self.assertEqual(by_name["TOTAL_LIABILITIES"].value, Decimal("200"))
        self.assertEqual(by_name["CURRENT_RATIO"].value, Decimal("2.00"))
        self.assertEqual(by_name["OPERATING_MARGIN"].value, Decimal("20.00"))
        self.assertEqual(by_name["CURRENT_RATIO"].page_number, 4)

    def test_research_multi_doc_multi_period_related_party_and_cashflow(self):
        # Verify deterministic multi-period extraction, related-party share math (134/1160=11.55%),
        # and cash flow vs net loss / interest reconciliation across all docs.
        aeth_p1 = {
            "chunk_id": "rp-aeth-1",
            "page_number": 1,
            "is_table": True,
            "text": (
                "### Consolidated Operations (Page 1)\n"
                "| Particulars(inUSDmillions) | FY2025 | FY2024 |\n"
                "| --- | --- | --- |\n"
                "| Revenuefromoperations | 1160 | 1480 |\n"
            ),
        }
        aeth_p3 = {
            "chunk_id": "rp-aeth-3",
            "page_number": 3,
            "is_table": False,
            "text": (
                "Basis for Qualified Opinion: Management recognized USD 134 million of software license "
                "revenue in Q4 FY2025 under multi-year contracts with an unconsolidated related-party entity "
                "(Vanguardia Holdings Ltd., controlled by a board director)."
            ),
        }
        series, pg, _ = self.research._extract_multi_year_metric([aeth_p1], "REVENUE")
        self.assertEqual(len(series), 2)
        self.assertEqual(series[0][0], 2025)
        self.assertEqual(str(series[0][1]), "1160")
        self.assertEqual(str(series[1][1]), "1480")
        self.assertEqual(pg, 1)

        from unittest.mock import patch
        self.repo.create_document({
            "document_id": "m3-aeth-doc",
            "workspace_id": self.workspace_id,
            "user_id": USER_ID,
            "sha256": "m3-aeth-hash",
            "filename": "aetherion_fy25.pdf",
            "stored_filename": "aetherion_fy25.pdf",
            "storage_path": "",
            "total_pages": 3,
            "indexed": 1,
            "metadata": {"company_name": "Aetherion Global Technologies Inc.", "fiscal_year": 2025, "currency": "USD", "unit": "MILLIONS"},
        })
        self.repo.store_financial_metrics("m3-aeth-doc", [
            {"metric_name": "REVENUE", "numeric_value": "1160", "currency": "USD", "unit": "MILLIONS", "fiscal_year": 2025, "citation": {"document_id": "m3-aeth-doc", "page_number": 1, "exact_quote": "Revenue 1,160"}},
            {"metric_name": "NET_INCOME", "numeric_value": "-198", "currency": "USD", "unit": "MILLIONS", "fiscal_year": 2025, "citation": {"document_id": "m3-aeth-doc", "page_number": 1, "exact_quote": "Net loss (198)"}},
            {"metric_name": "INTEREST_EXPENSE", "numeric_value": "118", "currency": "USD", "unit": "MILLIONS", "fiscal_year": 2025, "citation": {"document_id": "m3-aeth-doc", "page_number": 1, "exact_quote": "Interest expense 118"}},
            {"metric_name": "OPERATING_CASH_FLOW", "numeric_value": "-92", "currency": "USD", "unit": "MILLIONS", "fiscal_year": 2025, "citation": {"document_id": "m3-aeth-doc", "page_number": 2, "exact_quote": "Operating cash flow (92)"}},
        ])
        with patch.object(
            self.research,
            "_retrieve_chunks",
            return_value=[aeth_p1, aeth_p3],
        ):
            rp_ans = self.research.answer_question(
                "Identify any related-party transactions and what share of Aetherion revenue they represent.",
                document_ids=["m3-aeth-doc"],
                user_id=USER_ID,
            )
            self.assertIn("11.55%", rp_ans.answer)
            cf_ans = self.research.answer_question(
                "Compare Aetherion operating cash flow against its net loss and interest expense.",
                document_ids=["m3-aeth-doc"],
                user_id=USER_ID,
            )
            self.assertIn("-92", cf_ans.answer)
            self.assertIn("-198", cf_ans.answer)
            self.assertIn("118", cf_ans.answer)

    # ------------------------------------------------------------------
    # Report Agent (Milestone 4 Complete: 5 Sections)
    # ------------------------------------------------------------------

    def test_report_generates_executive_summary_and_key_financials(self):
        report = self.report.generate_report(
            self.doc_ids["acme"],
            user_id=USER_ID,
            comparison_document_ids=[self.doc_ids["zenith"]],
        )
        keys = [section.section_key for section in report.sections]
        self.assertEqual(
            keys,
            [
                "executive_summary",
                "key_financials",
                "red_flags",
                "company_comparison",
                "outlook",
            ],
        )
        summary = report.sections[0]
        self.assertIn("Acme", summary.content_markdown)
        self.assertIn("14,300", summary.content_markdown)
        key_financials = report.sections[1]
        self.assertIn("| Metric | Reported Value |", key_financials.content_markdown)
        self.assertIn("Revenue", key_financials.content_markdown)
        self.assertGreater(len(report.citations), 0)
        self.assertTrue(all(c.page_number >= 1 for c in report.citations))
        for citation in report.citations:
            self.assertTrue(citation.document_id)
            self.assertTrue(citation.document_name)
        self.assertEqual(report.planned_sections, [])

    def test_report_requires_validated_metrics(self):
        self.repo.create_document({
            "document_id": "m3-doc-empty",
            "workspace_id": self.workspace_id,
            "user_id": USER_ID,
            "sha256": "m3-empty-doc-hash",
            "filename": "empty_filing.pdf",
            "stored_filename": "empty_filing.pdf",
            "storage_path": "",
            "total_pages": 1,
        })
        with self.assertRaises(ValueError):
            self.report.generate_report("m3-doc-empty", user_id=USER_ID)


if __name__ == "__main__":
    unittest.main()
