"""Tests for PostgreSQL ownership parity, ReportRepository PostgreSQL mode, worker, and seed ingestion."""

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.agents.document_agent import DocumentAgentService
from app.agents.report_agent.report_repository import ReportRepository
from app.infrastructure.database import SQLiteRepository, SupabasePostgresRepository
from app.infrastructure.document_processing.seed_generator import generate_seed_pdf_files
from app.infrastructure.storage import LocalFileStorage
from app.infrastructure.vector_store import ChromaVectorStore
from app.schemas.research import GeneratedReport, ReportSection
import worker


class _FakeResult:
    def __init__(self, rows=None, scalar_val=None, rowcount=1):
        self._rows = rows or []
        self._scalar = scalar_val
        self.rowcount = rowcount

    def mappings(self):
        return self

    def scalars(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar(self):
        return self._scalar


class _FakeConn:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.calls.append((sql, params or {}))
        return self._handler(sql, params or {})


class _FakeEngine:
    def __init__(self, handler):
        self.conn = _FakeConn(handler)

    @contextmanager
    def begin(self):
        yield self.conn

    @contextmanager
    def connect(self):
        yield self.conn


def _make_postgres_repo(handler):
    repo = object.__new__(SupabasePostgresRepository)
    repo.database_url = "postgresql+psycopg://user:pass@localhost:5432/testdb"
    repo._fallback_repo = SQLiteRepository(db_path=":memory:")
    repo._engine = _FakeEngine(handler)
    repo._is_connected = True
    return repo


class TestPostgresOwnershipParity(unittest.TestCase):
    """Verify SupabasePostgresRepository exposes and enforces *_user_* ownership parity."""

    def test_interface_parity_with_sqlite(self):
        required_methods = [
            "get_or_create_default_workspace",
            "create_user_workspace",
            "get_user_workspace",
            "list_user_workspaces",
            "create_user_session",
            "get_user_session",
            "update_user_session_metadata",
            "duplicate_user_session",
            "list_user_sessions",
            "update_user_session",
            "delete_user_session",
            "get_user_document_by_sha256",
            "get_user_document",
            "delete_user_document",
            "list_user_documents",
        ]
        for method in required_methods:
            self.assertTrue(
                hasattr(SupabasePostgresRepository, method),
                f"SupabasePostgresRepository missing {method}",
            )

    def test_postgres_default_workspace_and_ownership_queries(self):
        workspaces = {}

        def handler(sql, params):
            upper = " ".join(sql.split()).upper()
            if upper.startswith("INSERT INTO WORKSPACES"):
                ws_id = params["ws_id"]
                workspaces.setdefault(
                    ws_id,
                    {
                        "workspace_id": ws_id,
                        "user_id": params["user_id"],
                        "name": params.get("name", "Default Workspace"),
                        "description": params.get("description", "Personal research workspace"),
                        "created_at": "2026-11-29T00:00:00+00:00",
                        "updated_at": "2026-11-29T00:00:00+00:00",
                    },
                )
                return _FakeResult()
            if "FROM WORKSPACES WHERE WORKSPACE_ID = :WS_ID AND USER_ID = :USER_ID" in upper:
                ws = workspaces.get(params["ws_id"])
                rows = [ws] if ws and ws["user_id"] == params["user_id"] else []
                return _FakeResult(rows=rows)
            if "COUNT(*)" in upper:
                return _FakeResult(scalar_val=0)
            return _FakeResult()

        repo = _make_postgres_repo(handler)
        ws = repo.get_or_create_default_workspace("user-pg-a")
        self.assertEqual(ws["workspace_id"], "default-user-pg-a")
        self.assertEqual(ws["user_id"], "user-pg-a")
        self.assertIsNone(repo.get_user_workspace("default-user-pg-a", "user-pg-b"))

    def test_postgres_create_document_enforces_owner_and_blocks_cross_user(self):
        def handler(sql, params):
            return _FakeResult(rows=[])

        repo = _make_postgres_repo(handler)
        with self.assertRaises(ValueError) as ctx:
            repo.create_document({
                "document_id": "doc-no-owner",
                "sha256": "abc",
                "filename": "test.pdf",
                "stored_filename": "test.pdf",
            })
        self.assertIn("owner is required", str(ctx.exception).lower())


class TestReportRepositoryPostgresSupport(unittest.TestCase):
    """Verify ReportRepository works on both SQLite and connected PostgreSQL."""

    def test_postgres_save_list_get_rename_delete(self):
        stored = {}

        def handler(sql, params):
            upper = " ".join(sql.split()).upper()
            if upper.startswith("CREATE TABLE") or upper.startswith("CREATE INDEX"):
                return _FakeResult()
            if upper.startswith("INSERT INTO AI_SAVED_REPORTS"):
                stored[params["report_id"]] = {
                    "report_id": params["report_id"],
                    "user_id": params["user_id"],
                    "generated_at": params["generated_at"],
                    "report_json": params["report_json"],
                }
                return _FakeResult()
            if "FROM AI_SAVED_REPORTS" in upper and "REPORT_ID = :REPORT_ID" in upper and upper.startswith("SELECT"):
                row = stored.get(params["report_id"])
                if row and row["user_id"] == params["user_id"]:
                    return _FakeResult(rows=[{"report_json": row["report_json"]}])
                return _FakeResult(rows=[])
            if "FROM AI_SAVED_REPORTS" in upper and upper.startswith("SELECT"):
                rows = [
                    {"report_json": r["report_json"]}
                    for r in stored.values()
                    if r["user_id"] == params["user_id"]
                ]
                return _FakeResult(rows=rows)
            if upper.startswith("UPDATE AI_SAVED_REPORTS"):
                row = stored.get(params["report_id"])
                if row and row["user_id"] == params["user_id"]:
                    row["report_json"] = params["report_json"]
                    return _FakeResult(rowcount=1)
                return _FakeResult(rowcount=0)
            if upper.startswith("DELETE FROM AI_SAVED_REPORTS"):
                row = stored.get(params["report_id"])
                if row and row["user_id"] == params["user_id"]:
                    stored.pop(params["report_id"])
                    return _FakeResult(rowcount=1)
                return _FakeResult(rowcount=0)
            return _FakeResult()

        pg_repo = _make_postgres_repo(handler)
        report_repo = ReportRepository(pg_repo)
        sample = GeneratedReport(
            report_id="rep-pg-1",
            title="Infosys FY25 Research Report",
            company_name="Infosys",
            document_id="doc-pg-1",
            comparison_document_ids=[],
            status="Completed",
            sections=[
                ReportSection(
                    section_key="executive_summary",
                    title="Executive Summary",
                    content_markdown="Summary",
                )
            ],
            citations=[],
            planned_sections=[],
            generated_at="2026-11-29T00:00:00+00:00",
        )

        report_repo.save_report("user-a", sample)
        self.assertEqual(len(report_repo.list_reports("user-a")), 1)
        self.assertEqual(len(report_repo.list_reports("user-b")), 0)
        renamed = report_repo.rename_report("rep-pg-1", "user-a", "Renamed Report")
        self.assertIsNotNone(renamed)
        self.assertEqual(report_repo.get_report("rep-pg-1", "user-a").title, "Renamed Report")
        self.assertIsNone(report_repo.get_report("rep-pg-1", "user-b"))
        self.assertFalse(report_repo.delete_report("rep-pg-1", "user-b"))
        self.assertTrue(report_repo.delete_report("rep-pg-1", "user-a"))

    def test_disconnected_postgres_falls_back_to_sqlite(self):
        disconnected = object.__new__(SupabasePostgresRepository)
        disconnected._is_connected = False
        disconnected._engine = None
        disconnected._fallback_repo = SQLiteRepository(db_path=":memory:")
        report_repo = ReportRepository(disconnected)
        self.assertEqual(report_repo._mode, "sqlite")


class TestWorkerAndSeedOwnership(unittest.TestCase):
    """Verify worker.process_single_job and ingest_seed_documents pass authenticated user_id."""

    def test_worker_passes_owner_user_id_without_file_bytes(self):
        repo = MagicMock()
        repo.get_document_by_id.return_value = {
            "document_id": "doc-worker-1",
            "user_id": "user-worker-a",
            "workspace_id": "ws-worker-a",
            "filename": "filing.pdf",
            "storage_path": "uploads/doc-worker-1.pdf",
        }
        job = {
            "job_id": "job-1",
            "document_id": "doc-worker-1",
            "workspace_id": "ws-worker-a",
            "session_id": "sess-1",
        }
        fake_state = MagicMock(is_failed=False, extracted_metrics_count=5, red_flag_count=1)
        with patch.object(
            worker.MultiAgentWorkflowOrchestrator,
            "run_pipeline",
            return_value=fake_state,
        ) as mock_pipeline:
            ok = worker.process_single_job(repo, job)

        self.assertTrue(ok)
        mock_pipeline.assert_called_once_with(
            document_id="doc-worker-1",
            filename="filing.pdf",
            storage_path="uploads/doc-worker-1.pdf",
            workspace_id="ws-worker-a",
            session_id="sess-1",
            user_id="user-worker-a",
            job_id="job-1",
        )
        repo.update_processing_job.assert_called_with(
            job_id="job-1",
            status="COMPLETED",
            current_stage="COMPLETED",
        )

    def test_worker_marks_missing_owner_failed(self):
        repo = MagicMock()
        repo.get_document_by_id.return_value = {"document_id": "doc-orphan", "user_id": None}
        ok = worker.process_single_job(repo, {"job_id": "job-2", "document_id": "doc-orphan"})
        self.assertFalse(ok)
        repo.update_processing_job.assert_called_once()
        self.assertEqual(repo.update_processing_job.call_args.kwargs["status"], "FAILED")

    def test_ingest_seed_documents_requires_user_and_indexes_into_owned_workspace(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_name:
            tmp = Path(tmp_name)
            seed_dir = tmp / "seed_docs"
            generate_seed_pdf_files(seed_dir)
            repo = SQLiteRepository(db_path=str(tmp / "seed.db"))
            storage = LocalFileStorage(upload_dir=str(tmp / "uploads"))
            vector = ChromaVectorStore(persist_dir=str(tmp / "chroma"), collection_name="test_seed_owned")
            service = DocumentAgentService(repository=repo, storage=storage, vector_store=vector)
            service.settings.seed_docs_dir = str(seed_dir)

            with self.assertRaises(TypeError):
                service.ingest_seed_documents()

            results = service.ingest_seed_documents(user_id="seed-user-1")
            self.assertEqual(len(results), 5)
            self.assertTrue(all(r.status == "Indexed" for r in results))
            owned_docs = repo.list_user_documents("seed-user-1")
            self.assertEqual(len(owned_docs), 5)
            self.assertTrue(all(d["workspace_id"] == "default-seed-user-1" for d in owned_docs))


if __name__ == "__main__":
    unittest.main()
