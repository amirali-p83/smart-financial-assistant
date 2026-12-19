import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import redis
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://sfa:sfa_dev_password@localhost:5432/sfa_test"
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
REQUIRE_SERVICES = os.environ.get("SFA_REQUIRE_SERVICES") == "1"


def _services_available() -> tuple[bool, str]:
    try:
        engine = create_engine(TEST_DATABASE_URL, connect_args={"connect_timeout": 2})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        redis.Redis.from_url(TEST_REDIS_URL, socket_connect_timeout=1).ping()
    except Exception as exc:
        return False, type(exc).__name__
    return True, ""


@pytest.fixture(scope="session")
def services() -> None:
    """Real PostgreSQL + Redis. Skipped locally when absent; a hard failure in CI."""
    ok, reason = _services_available()
    if not ok:
        message = f"PostgreSQL/Redis not reachable ({reason})"
        if REQUIRE_SERVICES:
            pytest.fail(message)
        pytest.skip(message)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        log_level="WARNING",
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


BACKEND_DIR = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    return config


@pytest.fixture(scope="session")
def engine(services: None) -> Iterator[Engine]:
    """Engine on the test database, with the schema created by the real migrations."""
    command.upgrade(alembic_config(), "head")
    test_engine = create_db_engine(TEST_DATABASE_URL)
    yield test_engine
    test_engine.dispose()


def _truncate_all(test_engine: Engine) -> None:
    # users is referenced (directly or not) by every table, so CASCADE empties them all.
    with test_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE users CASCADE"))


@pytest.fixture
def clean_engine(engine: Engine) -> Iterator[Engine]:
    _truncate_all(engine)
    yield engine
    _truncate_all(engine)


@pytest.fixture
def session_factory(clean_engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(clean_engine)
