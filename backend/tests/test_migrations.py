import pytest
from alembic import command
from sqlalchemy import create_engine, text

from tests.conftest import TEST_DATABASE_URL, alembic_config

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("services")]


def has_citext() -> bool:
    engine = create_engine(TEST_DATABASE_URL)
    with engine.connect() as conn:
        # Real PostgreSQL registers the citext *extension*; the sandbox bridge
        # (PGlite) has no extension control files, so migration 0001 falls back
        # to a citext DOMAIN with an ICU case-insensitive collation. Either
        # shape serves the schema, so both count as "citext present".
        found = conn.execute(
            text(
                "SELECT 1 WHERE EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'citext') "
                "OR EXISTS (SELECT 1 FROM pg_type WHERE typname = 'citext')"
            )
        ).scalar()
    engine.dispose()
    return found == 1


def test_upgrade_downgrade_roundtrip() -> None:
    config = alembic_config()
    command.downgrade(config, "base")
    assert not has_citext()
    command.upgrade(config, "head")
    assert has_citext()
    command.downgrade(config, "base")
    assert not has_citext()
    command.upgrade(config, "head")
    assert has_citext()
