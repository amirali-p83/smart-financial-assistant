from collections.abc import Callable, Iterator

import pytest
import redis
from fastapi import FastAPI
from sqlalchemy import Engine

from app.core.config import Settings
from app.main import create_app
from tests.api.helpers import PASSWORD, Clock, Person
from tests.conftest import TEST_DATABASE_URL, TEST_REDIS_URL

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean_redis(services: None) -> Iterator[None]:
    client = redis.Redis.from_url(TEST_REDIS_URL)
    client.flushdb()
    yield
    client.flushdb()
    client.close()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def api_settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=TEST_DATABASE_URL,
        redis_url=TEST_REDIS_URL,
        log_level="WARNING",
        refresh_cookie_secure=False,
        argon2_time_cost=1,
        argon2_memory_kib=8192,
        argon2_parallelism=1,
    )


@pytest.fixture
def make_app(
    clean_engine: Engine, api_settings: Settings, clock: Clock
) -> Iterator[Callable[..., FastAPI]]:
    created: list[FastAPI] = []

    def factory(**overrides: object) -> FastAPI:
        app = create_app(api_settings.model_copy(update=overrides), clock=clock)
        created.append(app)
        return app

    yield factory
    for app in created:  # TestClient without `with` never runs the lifespan shutdown
        app.state.redis.close()
        app.state.engine.dispose()


@pytest.fixture
def app(make_app: Callable[..., FastAPI]) -> FastAPI:
    return make_app()


@pytest.fixture
def make_person(app: FastAPI) -> Callable[..., Person]:
    def factory(*, email: str | None = None) -> Person:
        person = Person(app, email)
        assert person.register().status_code == 201
        assert person.login().status_code == 200
        return person

    return factory


@pytest.fixture
def me(make_person: Callable[..., Person]) -> Person:
    return make_person()


@pytest.fixture
def other(make_person: Callable[..., Person]) -> Person:
    return make_person()


__all__ = ["PASSWORD"]
