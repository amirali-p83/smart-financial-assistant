"""Assistant operations table (docs/07 §7.2 step 7): preview store for the AI assistant.

Every write intent parsed by the LLM is stored here as an `awaiting_confirmation`
row with a `payload_hash`. Only `confirm()` executes it through the financial
services. Rows expire after 10 minutes (enforced in the service layer; the
`expires_at` index supports cleanup). Row-level security mirrors the other
tenant tables.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_MATCH = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "assistant_operations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("intent", sa.Text(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("parsed_command", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("payload", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("payload_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'awaiting_confirmation'"), nullable=False),
        sa.Column("result", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assistant_operations")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_assistant_operations_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_assistant_operations_user_id_id")),
        sa.UniqueConstraint("user_id", "payload_hash", name=op.f("uq_assistant_operations_user_id_payload_hash")),
        sa.CheckConstraint(
            "status IN ('awaiting_confirmation','needs_clarification','confirmed','rejected','executed','expired','failed','unknown','query')",
            name=op.f("ck_assistant_operations_status"),
        ),
    )
    op.create_index(
        "ix_assistant_ops_user_id_status", "assistant_operations", ["user_id", "status"]
    )
    op.create_index("ix_assistant_ops_expires_at", "assistant_operations", ["expires_at"])

    op.execute("ALTER TABLE assistant_operations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE assistant_operations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON assistant_operations "
        f"USING ({USER_MATCH}) WITH CHECK ({USER_MATCH})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON assistant_operations")
    op.execute("ALTER TABLE assistant_operations NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE assistant_operations DISABLE ROW LEVEL SECURITY")
    op.drop_table("assistant_operations")
