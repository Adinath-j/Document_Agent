"""End-to-End Test for Milestone 2: Multi-Agent Ingestion, Extraction, and Risk Analysis."""

import tempfile
import unittest
from pathlib import Path

from app.agents.document_agent import DocumentAgentService
from app.infrastructure.database import SQLiteRepository
from app.infrastructure.document_processing.seed_generator import generate_seed_pdf_files
from app.infrastructure.storage import LocalFileStorage
from app.infrastructure.vector_store import ChromaVectorStore
from app.orchestration.workflow import MultiAgentWorkflowOrchestrator


class TestMilestone2EndToEnd(unittest.TestCase):
    """End-to-end pipeline test running Document Agent -> Extraction Agent -> Red Flag Agent."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self.temp_dir.name)
        self.seed_dir = tmp / "seed_docs"
        generate_seed_pdf_files(self.seed_dir)
        self.seed_file = self.seed_dir / "acme_tech_10k_fy25.pdf"

        self.repo = SQLiteRepository(db_path=str(tmp / "m2_e2e.db"))
        self.storage = LocalFileStorage(upload_dir=str(tmp / "uploads"))
        self.vector = ChromaVectorStore(persist_dir=str(tmp / "chroma"), collection_name="test_m2_e2e")

        import app.infrastructure.database.repository as repo_module
        import app.infrastructure.storage as storage_module
        import app.infrastructure.vector_store.factory as vs_factory

        self._orig_repo = repo_module._repository_instance
        self._orig_storage = storage_module._storage_instance
        self._orig_vs = vs_factory._vector_store_instance
        repo_module._repository_instance = self.repo
        storage_module._storage_instance = self.storage
        vs_factory._vector_store_instance = self.vector

        self.user_id = "user-m2-e2e"
        ws = self.repo.get_or_create_default_workspace(self.user_id)
        self.workspace_id = ws["workspace_id"]
        session = self.repo.create_user_session(
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            title="Acme Tech FY25 Analysis Session",
            description="E2E Research Session for Milestone 2",
        )
        self.session_id = session["session_id"]

    def tearDown(self):
        import app.infrastructure.database.repository as repo_module
        import app.infrastructure.storage as storage_module
        import app.infrastructure.vector_store.factory as vs_factory

        repo_module._repository_instance = self._orig_repo
        storage_module._storage_instance = self._orig_storage
        vs_factory._vector_store_instance = self._orig_vs
        self.temp_dir.cleanup()

    def test_milestone2_pipeline_execution(self):
        doc_service = DocumentAgentService()
        upload = doc_service.process_pdf_upload(
            file_bytes=self.seed_file.read_bytes(),
            filename=self.seed_file.name,
            workspace_id=self.workspace_id,
            session_id=self.session_id,
            user_id=self.user_id,
        )
        self.assertTrue(upload.indexed)

        # Run 3-agent sequential pipeline
        final_state = MultiAgentWorkflowOrchestrator.run_pipeline(
            document_id=upload.document_id,
            filename=self.seed_file.name,
            workspace_id=self.workspace_id,
            session_id=self.session_id,
            user_id=self.user_id,
        )

        self.assertFalse(final_state.is_failed)
        self.assertEqual(final_state.current_phase, "COMPLETED")
        self.assertTrue(final_state.is_indexed)
        self.assertGreater(final_state.total_pages, 0)
        self.assertGreater(final_state.chunk_count, 0)

        # Verify Extraction Agent output
        self.assertIsNotNone(final_state.extracted_financials)
        self.assertGreater(final_state.extracted_metrics_count, 0)
        metrics = final_state.extracted_financials.get("metrics", {})
        self.assertIn("REVENUE", metrics)
        self.assertEqual(metrics["REVENUE"]["value"], "14300.00")

        # Verify Red Flag Agent output
        self.assertIsNotNone(final_state.red_flag_findings)

        # Verify database persistence
        db_metrics = self.repo.get_financial_metrics(upload.document_id)
        self.assertGreater(len(db_metrics), 0)

        db_findings = self.repo.get_red_flag_findings(upload.document_id)
        self.assertIsInstance(db_findings, list)

        # Verify agent execution runs recorded
        runs = self.repo.get_agent_runs(upload.document_id)
        self.assertGreaterEqual(len(runs), 1)

        # Verify document associated with owned research session
        session = self.repo.get_user_session(self.session_id, self.user_id)
        self.assertIsNotNone(session)
        self.assertIn(upload.document_id, session["document_ids"])


if __name__ == "__main__":
    unittest.main()
