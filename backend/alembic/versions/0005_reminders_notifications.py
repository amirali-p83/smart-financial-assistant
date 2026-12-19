"""Reminders, notifications and job runs (phase 6, FR-09).

Revision ID: 0005
Revises: 0004

`reminders` holds one row per (source, offset) pair — UNIQUE(user_id, source_type,
source_id, offset_days) makes a repeat scheduling run a no-op at the database level
(ADR-0008: idempotent jobs). `notifications` are the in-app messages the user sees
(one per sent reminder, UNIQUE(reminder_id)); `job_runs` records each scheduler pass
for observability. The job tables are written by the system (Celery worker), so their
tenant policies match on user_id like every other tenant table; `job_runs` has no
user_id and therefore gets no RLS (it contains no financial data, by design).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_MATCH = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"

# Enum values live in VARCHAR(24) columns; the CHECK constraints below carry
# the allowed values (same pattern as migration 0002).
ENUM = sa.String(24)


def upgrade() -> None:
    op.create_table(
        "reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", ENUM, nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("offset_days", sa.Integer(), nullable=False),
        sa.Column("remind_on", sa.Date(), nullable=False),
        sa.Column("status", ENUM, server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_reminders_user_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "user_id",
            "source_type",
            "source_id",
            "offset_days",
            name=op.f("uq_reminders_user_id_source_type_source_id_offset_days"),
        ),
        sa.CheckConstraint(
            "source_type IN ('cheque', 'debt')", name=op.f("ck_reminders_source_type")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'cancelled')",
            name=op.f("ck_reminders_status"),
        ),
        sa.CheckConstraint(
            "offset_days >= 0 AND offset_days <= 365", name=op.f("ck_reminders_offset")
        ),
    )
    op.create_index(
        "ix_reminders_due",
        "reminders",
        ["remind_on", "status"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_reminders_user_id_source", "reminders", ["user_id", "source_type", "source_id"]
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("reminder_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reminder_id"],
            ["reminders.id"],
            name=op.f("fk_notifications_reminder_id_reminders"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("reminder_id", name=op.f("uq_notifications_reminder_id")),
    )
    op.create_index(
        "ix_notifications_unread",
        "notifications",
        ["user_id", "created_at"],
        postgresql_where=sa.text("read_at IS NULL"),
    )

    op.create_table(
        "job_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_name", sa.Text(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'running'"), nullable=False),
        sa.Column("processed_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_runs")),
        sa.CheckConstraint(
            "status IN ('running', 'success', 'failed')", name=op.f("ck_job_runs_status")
        ),
    )
    op.create_index("ix_job_runs_job_name_started", "job_runs", ["job_name", "started_at"])

    for table in ("reminders", "notifications"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({USER_MATCH}) WITH CHECK ({USER_MATCH})"
        )


def downgrade() -> None:
    op.execute("DROP POLICY tenant_isolation ON notifications")
    op.execute("ALTER TABLE notifications NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notifications DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY tenant_isolation ON reminders")
    op.execute("ALTER TABLE reminders NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE reminders DISABLE ROW LEVEL SECURITY")
    op.drop_table("job_runs")
    op.drop_table("notifications")
    op.drop_table("reminders")
