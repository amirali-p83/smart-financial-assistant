"""Authentication tables: refresh tokens and per-user settings (with row level security).

Revision ID: 0003
Revises: 0002

`refresh_tokens` is looked up by the digest of the presented token *before* the user is known,
so its policy accepts either the current user (`app.user_id`) or the digest of the token of the
current request (`app.token_hash`). Everything else works like the other tenant tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USER_MATCH = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
HASH_MATCH = "token_hash = NULLIF(current_setting('app.token_hash', true), '')"


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index("ix_refresh_tokens_user_id_family_id", "refresh_tokens", ["user_id", "family_id"])

    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_unit", sa.String(10), server_default="toman", nullable=False),
        sa.Column(
            "reminder_offsets",
            postgresql.ARRAY(sa.Integer()),
            server_default=sa.text("'{7,3,0}'"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_settings")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_settings_user_id_users"), ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "display_unit IN ('toman', 'rial')", name=op.f("ck_user_settings_display_unit")
        ),
        sa.CheckConstraint(
            "cardinality(reminder_offsets) <= 5", name=op.f("ck_user_settings_reminder_offsets_size")
        ),
    )

    for table in ("refresh_tokens", "user_settings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON refresh_tokens "
        f"USING ({USER_MATCH} OR {HASH_MATCH}) WITH CHECK ({USER_MATCH})"
    )
    op.execute(
        f"CREATE POLICY tenant_isolation ON user_settings USING ({USER_MATCH}) WITH CHECK ({USER_MATCH})"
    )


def downgrade() -> None:
    op.drop_table("user_settings")
    op.drop_table("refresh_tokens")
