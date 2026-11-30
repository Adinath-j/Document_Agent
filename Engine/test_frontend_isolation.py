import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import health

ENGINE = Path(__file__).resolve().parent
FRONTEND = ENGINE.parent / "Frontend" / "src"


class TestFrontendIsolation(unittest.TestCase):

    def read(self, filename):
        return (FRONTEND / filename).read_text(
            encoding="utf-8"
        )

    def test_report_storage_disabled(self):
        content = self.read("data/reportData.js")
        self.assertNotIn("localStorage.getItem(", content)
        self.assertNotIn("localStorage.setItem(", content)

    def test_knowledge_storage_disabled(self):
        content = self.read("data/knowledgeBaseData.js")
        self.assertNotIn("localStorage.getItem(", content)
        self.assertNotIn("localStorage.setItem(", content)

    def test_orchestration_storage_disabled(self):
        content = self.read("data/orchestrationData.js")
        self.assertNotIn("localStorage.getItem(", content)
        self.assertNotIn("localStorage.setItem(", content)

    def test_chat_storage_disabled(self):
        content = self.read("data/researchChatData.js")
        self.assertNotIn("localStorage.getItem(", content)
        self.assertNotIn("localStorage.setItem(", content)

    def test_legacy_cache_cleanup(self):
        content = self.read("context/AuthContext.jsx")

        keys = [
            "finresearch_reports_v6",
            "finresearch_kb_records_v3",
            "finresearch_orchestration_state_v4",
            "finresearch_chat_history_v5_"
        ]

        for key in keys:
            self.assertIn(key, content)

        self.assertNotIn("localStorage.clear()", content)

    def test_report_documents(self):
        content = self.read(
            "components/report/ReportConfigModal.jsx"
        )

        self.assertNotIn("INITIAL_DOCUMENTS", content)
        self.assertIn("api.listDocuments()", content)
        self.assertIn("documentId:", content)
        self.assertIn("comparisonDocumentIds:", content)

    def test_reports_route_and_dashboard_wired(self):
        app_content = self.read("App.jsx")
        self.assertIn("<ReportView", app_content)
        self.assertNotIn('<StubPage\n              milestone="Milestone 4"', app_content)

        dash_content = self.read("pages/Dashboard.jsx")
        self.assertIn("api.listReports()", dash_content)
        self.assertNotIn("getStoredReports", dash_content)
        self.assertNotIn("localStorage", dash_content)

        sidebar_content = self.read("components/Sidebar.jsx")
        self.assertIn("research_agent", sidebar_content)
        self.assertIn("report_agent", sidebar_content)
        self.assertIn("settings", sidebar_content)

    def test_no_default_fake_report(self):
        content = self.read("pages/ReportView.jsx")
        self.assertNotIn("INITIAL_REPORTS[0]", content)

    def test_no_fabricated_report_preview(self):
        content = self.read(
            "components/report/ReportPreview.jsx"
        )

        self.assertNotIn(
            "|| generateStructuredReportContent(report)",
            content
        )

    def test_public_health_information(self):
        app = FastAPI()
        app.include_router(health.router)

        mock_health = {
            "status": "healthy",
            "app_name": "Test App",
            "version": "1.0.0",
            "environment": "test",
            "database": {"provider": "SQLiteRepository", "connected": True},
            "storage": {"healthy": True, "provider": "local", "writable": True},
            "vector_store": {
                "provider": "ChromaVectorStore",
                "healthy": True,
                "collection": "test_chunks",
                "total_indexed_chunks": 500,
            },
            "embedding_engine": {
                "provider": "hashing",
                "model": "hashed-bow-384",
                "dimension": 384,
            },
            "llm_engine": {
                "provider": "mock",
                "model": "gpt-4o",
                "reasoning_effort": "high",
                "credentials_configured": True,
            },
            "worker_queue": {
                "queued_jobs": 0,
                "processing_jobs": 0,
                "poll_interval_seconds": 3,
            },
        }

        with patch.object(
            health,
            "_internal_health_check",
            return_value=mock_health,
        ):
            response = TestClient(app).get("/health")

            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["status"], "healthy")
            for key in (
                "database",
                "storage",
                "vector_store",
                "embedding_engine",
                "llm_engine",
            ):
                self.assertIn(key, payload)
            self.assertNotIn("upload_dir", payload["storage"])

    def test_health_failure(self):
        app = FastAPI()
        app.include_router(health.router)

        with patch.object(
            health,
            "_internal_health_check",
            side_effect=RuntimeError("Private error")
        ):
            response = TestClient(app).get("/health")
            payload = response.json()
            self.assertEqual(payload["status"], "degraded")
            self.assertNotIn("Private error", str(payload))


if __name__ == "__main__":
    unittest.main(verbosity=2)