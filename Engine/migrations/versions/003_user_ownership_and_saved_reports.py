"""Milestone 4: user ownership parity and ai_saved_reports persistence.

Revision ID: 003_user_ownership_and_saved_reports
Revises: 002_research_session_messages
Create Date: 2026-11-29 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "003_user_ownership_and_saved_reports"
down_revision = "002_research_session_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS user_id VARCHAR(64);
        ALTER TABLE research_sessions ADD COLUMN IF NOT EXISTS user_id VARCHAR(64);
        ALTER TABLE research_sessions ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb;
        ALTER TABLE ai_documents DROP CONSTRAINT IF EXISTS ai_documents_sha256_key;
        """
    )
    op.create_index("idx_ai_documents_user", "ai_documents", ["user_id"], if_not_exists=True)
    op.create_index(
        "idx_ai_documents_user_sha256",
        "ai_documents",
        ["user_id", "sha256"],
        unique=True,
        if_not_exists=True,
    )

    op.create_table(
        "ai_saved_reports",
        sa.Column("report_id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("generated_at", sa.String(64), nullable=False),
        sa.Column("report_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    )
    op.create_index(
        "idx_saved_reports_user",
        "ai_saved_reports",
        ["user_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("idx_saved_reports_user", table_name="ai_saved_reports", if_exists=True)
    op.drop_table("ai_saved_reports")
    op.drop_index("idx_ai_documents_user_sha256", table_name="ai_documents", if_exists=True)
    op.drop_index("idx_ai_documents_user", table_name="ai_documents", if_exists=True)
