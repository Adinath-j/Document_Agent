import threading
import weakref
from sqlalchemy import text

from app.infrastructure.database import (
    SQLiteRepository,
    SupabasePostgresRepository,
    get_database_repository,
)
from app.schemas.research import GeneratedReport

_SCHEMA_LOCK = threading.Lock()
_INITIALIZED_PG_ENGINES: "weakref.WeakSet" = weakref.WeakSet()
_INITIALIZED_SQLITE_PATHS: set = set()


class ReportRepository:
    """User-isolated persistence for saved research dossiers (SQLite & PostgreSQL)."""

    def __init__(self, repository=None):
        target = repository if repository is not None else get_database_repository()

        if isinstance(target, SupabasePostgresRepository):
            if target._is_connected and target._engine is not None:
                self.repo = target
                self._engine = target._engine
                self._mode = "postgres"
                self._init_postgres_schema()
                return
            target = target._fallback_repo

        if isinstance(target, SQLiteRepository):
            self.repo = target
            self._engine = None
            self._mode = "sqlite"
            self._init_sqlite_schema()
            return

        raise RuntimeError("Report persistence requires SQLite or PostgreSQL")

    def _init_sqlite_schema(self) -> None:
        db_key = str(getattr(self.repo, "db_path", id(self.repo)))
        if db_key in _INITIALIZED_SQLITE_PATHS:
            return
        with _SCHEMA_LOCK:
            if db_key in _INITIALIZED_SQLITE_PATHS:
                return
            with self.repo._get_connection() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS ai_saved_reports (
                        report_id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        generated_at TEXT NOT NULL,
                        report_json TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS
                    idx_saved_reports_user
                    ON ai_saved_reports(user_id)
                    """
                )
            _INITIALIZED_SQLITE_PATHS.add(db_key)

    def _init_postgres_schema(self) -> None:
        if self._engine in _INITIALIZED_PG_ENGINES:
            return
        with _SCHEMA_LOCK:
            if self._engine in _INITIALIZED_PG_ENGINES:
                return
            with self._engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        CREATE TABLE IF NOT EXISTS ai_saved_reports (
                            report_id VARCHAR(64) PRIMARY KEY,
                            user_id VARCHAR(64) NOT NULL,
                            generated_at VARCHAR(64) NOT NULL,
                            report_json JSONB NOT NULL
                        )
                        """
                    )
                )
                conn.execute(
                    text(
                        """
                        CREATE INDEX IF NOT EXISTS idx_saved_reports_user
                        ON ai_saved_reports(user_id)
                        """
                    )
                )
            _INITIALIZED_PG_ENGINES.add(self._engine)

    @staticmethod
    def _deserialize_report(payload) -> GeneratedReport:
        if isinstance(payload, str):
            return GeneratedReport.model_validate_json(payload)
        return GeneratedReport.model_validate(payload)

    def save_report(self, user_id, report):
        report_json = report.model_dump_json()
        if self._mode == "postgres":
            with self._engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO ai_saved_reports
                        (report_id, user_id, generated_at, report_json)
                        VALUES (:report_id, :user_id, :generated_at, CAST(:report_json AS jsonb))
                        """
                    ),
                    {
                        "report_id": report.report_id,
                        "user_id": user_id,
                        "generated_at": report.generated_at,
                        "report_json": report_json,
                    },
                )
            return report

        with self.repo._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO ai_saved_reports
                (report_id, user_id, generated_at, report_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    report.report_id,
                    user_id,
                    report.generated_at,
                    report_json,
                ),
            )
        return report

    def list_reports(self, user_id):
        if self._mode == "postgres":
            with self._engine.connect() as conn:
                rows = conn.execute(
                    text(
                        """
                        SELECT report_json
                        FROM ai_saved_reports
                        WHERE user_id = :user_id
                        ORDER BY generated_at DESC
                        """
                    ),
                    {"user_id": user_id},
                ).mappings().all()
            return [self._deserialize_report(row["report_json"]) for row in rows]

        with self.repo._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT report_json
                FROM ai_saved_reports
                WHERE user_id = ?
                ORDER BY generated_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [self._deserialize_report(row["report_json"]) for row in rows]

    def get_report(self, report_id, user_id):
        if self._mode == "postgres":
            with self._engine.connect() as conn:
                row = conn.execute(
                    text(
                        """
                        SELECT report_json
                        FROM ai_saved_reports
                        WHERE report_id = :report_id AND user_id = :user_id
                        """
                    ),
                    {"report_id": report_id, "user_id": user_id},
                ).mappings().first()
            if row is None:
                return None
            return self._deserialize_report(row["report_json"])

        with self.repo._get_connection() as conn:
            row = conn.execute(
                """
                SELECT report_json
                FROM ai_saved_reports
                WHERE report_id = ? AND user_id = ?
                """,
                (report_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return self._deserialize_report(row["report_json"])

    def rename_report(self, report_id, user_id, title):
        report = self.get_report(report_id, user_id)
        if report is None:
            return None

        report.title = title
        updated_json = report.model_dump_json()

        if self._mode == "postgres":
            with self._engine.begin() as conn:
                cursor = conn.execute(
                    text(
                        """
                        UPDATE ai_saved_reports
                        SET report_json = CAST(:report_json AS jsonb)
                        WHERE report_id = :report_id AND user_id = :user_id
                        """
                    ),
                    {
                        "report_json": updated_json,
                        "report_id": report_id,
                        "user_id": user_id,
                    },
                )
                if cursor.rowcount == 0:
                    return None
            return report

        with self.repo._get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE ai_saved_reports
                SET report_json = ?
                WHERE report_id = ? AND user_id = ?
                """,
                (updated_json, report_id, user_id),
            )
            if cursor.rowcount == 0:
                return None
        return report

    def delete_report(self, report_id, user_id):
        if self._mode == "postgres":
            with self._engine.begin() as conn:
                cursor = conn.execute(
                    text(
                        """
                        DELETE FROM ai_saved_reports
                        WHERE report_id = :report_id AND user_id = :user_id
                        """
                    ),
                    {"report_id": report_id, "user_id": user_id},
                )
                return cursor.rowcount > 0

        with self.repo._get_connection() as conn:
            cursor = conn.execute(
                """
                DELETE FROM ai_saved_reports
                WHERE report_id = ? AND user_id = ?
                """,
                (report_id, user_id),
            )
            return cursor.rowcount > 0
