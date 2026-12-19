"""The ORM models and the Alembic migrations must describe the same schema."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, text

import app.models  # noqa: F401  (registers tables)
from app.db.base import Base

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("services")]


def test_models_match_migrations(engine: Engine) -> None:
    with engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    assert differences == []


def test_every_tenant_table_has_forced_rls_and_a_policy(engine: Engine) -> None:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                       (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname)
                  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'
                """
            )
        ).all()
    by_table = {name: (rls, forced, policies) for name, rls, forced, policies in rows}
    assert set(by_table) == {t.name for t in Base.metadata.sorted_tables}
    for name, (rls, forced, policies) in by_table.items():
        if name == "users":
            assert (rls, policies) == (False, 0)  # login must find a user before any context exists
        elif name == "job_runs":
            # system table: no user_id, no financial data (docs/03 §3.3) — RLS has nothing to key on
            assert (rls, forced, policies) == (False, False, 0), name
        else:
            assert (rls, forced, policies) == (True, True, 1), name
