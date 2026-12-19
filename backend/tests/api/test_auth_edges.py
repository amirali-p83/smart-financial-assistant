"""Less common authentication paths that still matter for security."""

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.domain.errors import RuleViolation
from app.services.auth import AuthService
from tests.api.helpers import Clock, Person
from tests.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.integration


def sql(statement: str, **params: object) -> object:
    engine = create_engine(TEST_DATABASE_URL)
    try:
        with engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.scalar() if result.returns_rows else None
    finally:
        engine.dispose()


def test_a_stronger_hashing_policy_upgrades_stored_hashes_at_login(
    make_app: Callable[..., FastAPI],
) -> None:
    person = Person(make_app())
    person.register()
    old = sql("SELECT password_hash FROM users")
    assert isinstance(old, str) and "t=1," in old

    stronger = Person(make_app(argon2_time_cost=2), person.email)
    assert stronger.login().status_code == 200
    new = sql("SELECT password_hash FROM users")
    assert isinstance(new, str) and "t=2," in new and new != old
    assert Person(make_app(), person.email).login().status_code == 200  # still verifies


def test_deactivating_a_user_kills_the_refresh_session(me: Person) -> None:
    sql("UPDATE users SET is_active = false")
    response = me.refresh()
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"
    assert sql("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL") == 0


def test_missing_settings_rows_are_created_on_demand(me: Person) -> None:
    sql("DELETE FROM user_settings")
    assert me.data(me.get("/auth/me"), 200)["settings"]["display_unit"] == "toman"
    sql("DELETE FROM user_settings")
    assert (
        me.data(me.patch("/me/settings", {"display_unit": "rial"}), 200)["display_unit"] == "rial"
    )
    assert sql("SELECT display_unit FROM user_settings") == "rial"


def test_the_service_validates_settings_even_without_the_api_schema(
    me: Person, session_factory: sessionmaker[Session], api_settings: Settings, clock: Clock
) -> None:
    with session_factory() as session:
        auth = AuthService(session, api_settings, clock=clock)
        assert me.user_id is not None
        import uuid

        with pytest.raises(RuleViolation):
            auth.update_settings(uuid.UUID(me.user_id), display_unit="dollar")
        with pytest.raises(RuleViolation):
            auth.update_settings(uuid.UUID(me.user_id), reminder_offsets=[400])
