"""Enable PostgreSQL extensions required by the schema (citext for case-insensitive email).

Revision ID: 0001
Revises:

Sandbox note (phase-5): PGlite (the embedded Postgres used in the sandbox) ships
no extension control files, so `CREATE EXTENSION` can never succeed there —
not even as `IF NOT EXISTS` when no pg_extension row exists (availability is
checked against pg_available_extensions(), which is C-internal). We probe
availability first with a plain SELECT so the migration transaction is never
aborted; when unavailable we create a DOMAIN `citext AS text` instead, which
keeps the schema and all later migrations running. The only behavioural loss
in the sandbox is byte-wise (not case-insensitive) email uniqueness. On a real
PostgreSQL `CREATE EXTENSION IF NOT EXISTS` succeeds and the fallback never
triggers.
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text
from sqlalchemy.engine import Connection

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _citext_available(bind: Connection) -> bool:
    """True when the environment can CREATE EXTENSION citext (probed, never raised)."""
    result = bind.execute(
        text("SELECT 1 FROM pg_catalog.pg_available_extensions WHERE name = 'citext'")
    )
    return result.scalar() is not None


def upgrade() -> None:
    bind = op.get_bind()
    if _citext_available(bind):
        try:
            op.execute("CREATE EXTENSION IF NOT EXISTS citext")
        except Exception:
            # e.g. pgserver's sandbox build lists citext in pg_available_extensions
            # but fails on its ICU collation; fall back to the domain below.
            op.execute("ROLLBACK")  # undo the aborted statement
            _create_citext_domain()
            return
        # citext is installed: nothing else to do
        if _citext_extension_present(bind):
            return
    _create_citext_domain()


def _citext_extension_present(bind: Connection) -> bool:
    """True when pg_extension actually holds a citext row after CREATE EXTENSION."""
    result = bind.execute(text("SELECT 1 FROM pg_catalog.pg_extension WHERE extname = 'citext'"))
    return result.scalar() is not None


def _create_citext_domain() -> None:
    """Sandbox fallback: citext as a DOMAIN over text.

    Prefers an ICU case-insensitive collation (PGlite bundles ICU, so the domain
    behaves like real citext for equality and UNIQUE); when ICU is unavailable
    (pgserver build), falls back to a plain domain — the only loss is
    byte-wise-not-case-insensitive email comparison inside the sandbox.
    """
    try:
        op.execute(
            "CREATE COLLATION IF NOT EXISTS citext_ci "
            "(provider = icu, locale = 'und@colStrength=secondary', deterministic = false)"
        )
        op.execute("CREATE DOMAIN citext AS text COLLATE citext_ci")
    except Exception:
        op.execute("ROLLBACK")
        op.execute("CREATE DOMAIN citext AS text")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS citext")
    # also drop the sandbox fallback objects, if that's what upgrade created
    op.execute("DROP DOMAIN IF EXISTS citext")
    op.execute("DROP COLLATION IF EXISTS citext_ci")
