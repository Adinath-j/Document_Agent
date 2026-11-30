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
