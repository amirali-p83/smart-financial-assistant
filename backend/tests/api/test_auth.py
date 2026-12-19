"""Registration, login, token rotation, logout, CSRF, rate limits (docs/adr/0006, T-04…T-06)."""

import io
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.core.logging import JsonFormatter
from app.models import AuditLog, Category, RefreshToken, User, UserSettings
from tests.api.helpers import ORIGIN, PASSWORD, Clock, Person, unique_email
from tests.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.integration


def db_scalar(statement: object) -> object:
    engine = create_engine(TEST_DATABASE_URL)
    try:
        with Session(engine) as session:
            session.execute(text("SELECT set_config('app.token_hash', '', true)"))
            return session.execute(statement).scalar()  # type: ignore[call-overload]
    finally:
        engine.dispose()


# ------------------------------------------------------------------ register
def test_register_creates_user_settings_and_default_categories(app: FastAPI) -> None:
    person = Person(app, "  Ali.Rezaei@Example.COM ")
    response = person.register(full_name="علی رضایی", business_name="مغازه رضایی")
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["email"] == "ali.rezaei@example.com"  # normalised
    assert data["full_name"] == "علی رضایی"
    assert "password" not in json.dumps(data) and "hash" not in json.dumps(data)

    user_id = data["id"]
    stored = db_scalar(select(User.password_hash).where(User.id == user_id))
    assert isinstance(stored, str) and stored.startswith("$argon2id$")
    assert PASSWORD not in stored
    engine = create_engine(TEST_DATABASE_URL)
    with Session(engine) as session:
        session.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": user_id})
        assert session.get(UserSettings, user_id).reminder_offsets == [7, 3, 0]  # type: ignore[union-attr]
        assert session.execute(select(func.count()).select_from(Category)).scalar_one() == 9
        actions = session.execute(select(AuditLog.action)).scalars().all()
        assert actions == ["user.register"]
    engine.dispose()


def test_register_rejects_a_duplicate_email_case_insensitively(app: FastAPI) -> None:
    Person(app, "dup@example.com").register()
    again = Person(app, "DUP@example.com").register()
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.parametrize(
    ("password", "issue"),
    [
        ("short1A!", "too_short"),
        ("x" * 129, "too_long"),
        ("1234567890", "too_simple"),
        ("aaaaaaaaaaaa", "too_simple"),
        ("my-ali.rezaei-pass", "contains_email"),
    ],
)
def test_register_rejects_weak_passwords(app: FastAPI, password: str, issue: str) -> None:
    response = Person(app, "ali.rezaei@example.com").register(password=password)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "WEAK_PASSWORD"
    assert error["details"] == [{"field": "password", "issue": issue}]


def test_register_validates_the_request_shape(app: FastAPI) -> None:
    client = TestClient(app, raise_server_exceptions=False)
    bad_email = client.post("/api/v1/auth/register", json={"email": "nope", "password": PASSWORD})
    assert bad_email.status_code == 422
    assert bad_email.json()["error"]["details"][0]["field"] == "email"
    extra = client.post(
        "/api/v1/auth/register",
        json={"email": unique_email(), "password": PASSWORD, "is_admin": True},
    )
    assert extra.status_code == 422
    assert extra.json()["error"]["details"][0]["issue"] == "extra_forbidden"


def test_concurrent_registrations_of_one_address_create_one_user(make_app) -> None:  # type: ignore[no-untyped-def]
    app = make_app(rate_limit_enabled=False)  # this test is about the database race
    email = unique_email()
    barrier = threading.Barrier(6)

    def attempt(_: int) -> int:
        person = Person(app, email)
        barrier.wait()
        return person.register().status_code

    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(attempt, range(6)))
    assert codes == [201, 409, 409, 409, 409, 409]


# --------------------------------------------------------------------- login
def test_login_returns_a_token_and_a_hardened_cookie(app: FastAPI) -> None:
    person = Person(app)
    person.register()
    response = person.login()
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["token_type"] == "bearer" and data["expires_in"] == 900
    assert data["user"]["email"] == person.email

    cookie = response.headers["set-cookie"]
    lowered = cookie.lower()
    assert cookie.startswith("sfa_refresh=")
    assert "httponly" in lowered and "samesite=strict" in lowered
    assert "path=/api/v1/auth" in lowered and f"max-age={30 * 86400}" in lowered
    assert "secure" not in lowered.replace("samesite", "")  # test settings: plain http


def test_the_cookie_is_secure_when_configured(make_app) -> None:  # type: ignore[no-untyped-def]
    person = Person(make_app(refresh_cookie_secure=True))
    person.register()
    assert "secure" in person.login().headers["set-cookie"].lower().split("; ")


def test_wrong_password_and_unknown_user_look_identical(app: FastAPI) -> None:
    person = Person(app)
    person.register()
    wrong = person.login(password="Wrong-Password-1")
    ghost = Person(app).login()
    assert wrong.status_code == ghost.status_code == 401

    def clean(response: Response) -> dict[str, object]:
        return {**response.json()["error"], "request_id": None}

    assert clean(wrong) == clean(ghost)
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert wrong.headers["www-authenticate"] == "Bearer"
    assert "sfa_refresh" not in wrong.headers.get("set-cookie", "")


def test_login_always_spends_one_password_verification(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from argon2 import PasswordHasher

    from app.core.security import verify_password as real

    calls: list[str] = []

    def counting(hasher: PasswordHasher, stored: str, password: str) -> bool:
        calls.append(stored[:10])
        return real(hasher, stored, password)

    monkeypatch.setattr("app.services.auth.verify_password", counting)
    Person(app).login()  # unknown e-mail address
    assert len(calls) == 1 and calls[0].startswith("$argon2id$")


def test_inactive_users_cannot_log_in(app: FastAPI) -> None:
    person = Person(app)
    person.register()
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false"))
    engine.dispose()
    assert person.login().json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_is_case_insensitive_for_the_email(app: FastAPI) -> None:
    Person(app, "mixed@example.com").register()
    assert Person(app, "MIXED@Example.com").login().status_code == 200


# -------------------------------------------------------------- access tokens
def test_me_returns_the_profile_and_settings(me: Person) -> None:
    data = me.data(me.get("/auth/me"), 200)
    assert data["user"]["email"] == me.email
    assert data["settings"] == {"display_unit": "toman", "reminder_offsets": [7, 3, 0]}


def test_missing_and_malformed_credentials_are_rejected(app: FastAPI, me: Person) -> None:
    client = TestClient(app, raise_server_exceptions=False)
    for headers in (
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Basic {me.token}"},
        {"Authorization": "Bearer " + "a." * 40},
    ):
        response = client.get("/api/v1/auth/me", headers=headers)
        assert response.status_code == 401, headers
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        assert response.headers["www-authenticate"] == "Bearer"


def test_tokens_with_a_wrong_signature_or_no_signature_are_rejected(
    app: FastAPI, me: Person, clock: Clock
) -> None:
    client = TestClient(app, raise_server_exceptions=False)
    now = int(clock.now.timestamp())
    base = {
        "iss": "sfa",
        "typ": "access",
        "sub": me.user_id,
        "jti": "j",
        "iat": now,
        "exp": now + 900,
    }
    attacks = {
        "wrong key": jwt.encode(base, "another-secret-key-of-32-characters!!", algorithm="HS256"),
        "alg none": jwt.encode(base, key=None, algorithm="none"),
        "wrong issuer": jwt.encode(
            {**base, "iss": "evil"},
            "dev-only-insecure-secret-change-me-0123456789",
            algorithm="HS256",
        ),
        "wrong type": jwt.encode(
            {**base, "typ": "refresh"},
            "dev-only-insecure-secret-change-me-0123456789",
            algorithm="HS256",
        ),
        "no subject": jwt.encode(
            {k: v for k, v in base.items() if k != "sub"},
            "dev-only-insecure-secret-change-me-0123456789",
            algorithm="HS256",
        ),
    }
    for name, token in attacks.items():
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, name


def test_expired_access_tokens_are_reported_as_expired(me: Person, clock: Clock) -> None:
    clock.advance(minutes=14, seconds=59)
    assert me.get("/auth/me").status_code == 200
    clock.advance(seconds=2)
    response = me.get("/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_a_token_stops_working_when_its_user_is_deactivated(app: FastAPI, me: Person) -> None:
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false"))
    engine.dispose()
    assert me.get("/auth/me").status_code == 401


# ------------------------------------------------------------ refresh rotation
def test_refresh_rotates_the_token_and_issues_a_working_access_token(
    me: Person, clock: Clock
) -> None:
    first_cookie = me.refresh_cookie
    clock.advance(minutes=20)  # the old access token has expired by now
    assert me.get("/auth/me").status_code == 401
    response = me.refresh()
    assert response.status_code == 200, response.text
    assert me.refresh_cookie and me.refresh_cookie != first_cookie
    assert me.get("/auth/me").status_code == 200


def test_refresh_tokens_are_stored_only_as_digests(me: Person) -> None:
    raw = me.refresh_cookie
    assert raw
    engine = create_engine(TEST_DATABASE_URL)
    with Session(engine) as session:
        session.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": me.user_id})
        hashes = session.execute(select(RefreshToken.token_hash)).scalars().all()
    engine.dispose()
    assert hashes and raw not in hashes and all(len(h) == 64 for h in hashes)


def test_reusing_a_rotated_token_revokes_the_whole_session(me: Person, clock: Clock) -> None:
    stolen = me.refresh_cookie
    assert stolen
    clock.advance(minutes=1)
    assert me.refresh().status_code == 200
    newest = me.refresh_cookie
    clock.advance(minutes=1)

    me.set_refresh_cookie(stolen)  # an attacker replays the old token
    attack = me.refresh()
    assert attack.status_code == 401
    assert attack.json()["error"]["code"] == "TOKEN_REUSE_DETECTED"
    assert "max-age=0" in attack.headers["set-cookie"].lower()  # cookie cleared

    me.set_refresh_cookie(newest)  # the legitimate, newest token is dead too
    victim = me.refresh()
    assert victim.status_code == 401
    assert victim.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


def test_a_token_replayed_within_the_grace_window_is_a_retry_not_theft(
    me: Person, clock: Clock
) -> None:
    old = me.refresh_cookie
    assert old
    clock.advance(minutes=1)
    assert me.refresh().status_code == 200
    newest = me.refresh_cookie

    clock.advance(seconds=5)  # another tab sent the same cookie a moment later
    me.set_refresh_cookie(old)
    race = me.refresh()
    assert race.status_code == 401 and race.json()["error"]["code"] == "REFRESH_RACE"
    assert "sfa_refresh" not in race.headers.get("set-cookie", "")  # newer cookie is kept

    me.set_refresh_cookie(newest)
    assert me.refresh().status_code == 200  # the session survived


def test_two_simultaneous_refreshes_do_not_log_the_user_out(app: FastAPI, me: Person) -> None:
    cookie = me.refresh_cookie
    assert cookie
    barrier = threading.Barrier(2)

    def attempt(_: int) -> tuple[int, str]:
        browser = Person(app, me.email)
        browser.set_refresh_cookie(cookie)
        barrier.wait()
        response = browser.refresh()
        return response.status_code, response.json().get("error", {}).get("code", "")

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(pool.map(attempt, range(2)))
    assert outcomes == [(200, ""), (401, "REFRESH_RACE")]


def test_expired_refresh_tokens_are_rejected(me: Person, clock: Clock) -> None:
    clock.advance(days=31)
    response = me.refresh()
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_refresh_without_or_with_a_garbage_cookie(app: FastAPI, me: Person) -> None:
    nobody = Person(app)
    assert nobody.refresh().json()["error"]["code"] == "INVALID_REFRESH_TOKEN"
    me.set_refresh_cookie("garbage-token")
    assert me.refresh().json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


# ---------------------------------------------------------------------- CSRF
def test_refresh_and_logout_require_the_client_header_and_a_trusted_origin(me: Person) -> None:
    for call in (me.client.post,):
        for path in ("/api/v1/auth/refresh", "/api/v1/auth/logout"):
            missing = call(path)
            assert missing.status_code == 403
            assert missing.json()["error"]["code"] == "CSRF_HEADER_MISSING"
            evil = call(path, headers={"X-SFA-Client": "web", "Origin": "https://evil.example"})
            assert evil.status_code == 403
            assert evil.json()["error"]["code"] == "CSRF_ORIGIN_NOT_ALLOWED"
    assert me.refresh_cookie  # nothing was consumed by the rejected requests
    assert (
        me.client.post(
            "/api/v1/auth/refresh", headers={"X-SFA-Client": "web", "Origin": ORIGIN}
        ).status_code
        == 200
    )


# -------------------------------------------------------------------- logout
def test_logout_revokes_the_session_and_clears_the_cookie(me: Person) -> None:
    cookie = me.refresh_cookie
    assert cookie
    response = me.logout()
    assert response.status_code == 200 and response.json()["data"] == {"status": "ok"}
    assert "max-age=0" in response.headers["set-cookie"].lower()
    me.set_refresh_cookie(cookie)
    assert me.refresh().status_code == 401


def test_logout_is_idempotent_and_only_ends_the_current_session(app: FastAPI, me: Person) -> None:
    second_browser = Person(app, me.email)
    assert second_browser.login().status_code == 200
    assert me.logout().status_code == 200
    assert me.logout().status_code == 200  # no cookie any more: still fine
    assert second_browser.refresh().status_code == 200  # the other session is untouched


# -------------------------------------------------------------- rate limiting
def test_login_is_limited_per_address_and_email(app: FastAPI) -> None:
    person = Person(app)
    person.register()
    statuses = [person.login(password="Wrong-Password-1").status_code for _ in range(6)]
    assert statuses == [401, 401, 401, 401, 401, 429]
    limited = person.login()
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) >= 1
    other = Person(app)
    other.register()
    assert other.login().status_code == 200  # a different e-mail is not affected


def test_forged_forwarded_for_headers_do_not_bypass_the_limit(app: FastAPI) -> None:
    person = Person(app)
    person.register()
    codes = [
        person.client.post(
            "/api/v1/auth/login",
            json={"email": person.email, "password": "Wrong-Password-1"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        ).status_code
        for i in range(6)
    ]
    assert codes[-1] == 429  # proxies are not trusted by default


def test_a_trusted_proxy_makes_the_forwarded_address_count(make_app) -> None:  # type: ignore[no-untyped-def]
    app = make_app(trusted_proxy_count=1)
    person = Person(app)
    person.register()

    def attempt(ip: str) -> int:
        return person.client.post(
            "/api/v1/auth/login",
            json={"email": person.email, "password": "Wrong-Password-1"},
            headers={"X-Forwarded-For": f"203.0.113.9, {ip}"},  # the last entry is the proxy's
        ).status_code

    assert [attempt("198.51.100.1") for _ in range(6)][-1] == 429
    assert attempt("198.51.100.2") == 401  # a different client address has its own budget


def test_registration_is_limited_per_address(app: FastAPI) -> None:
    codes = [Person(app).register().status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_login_fails_closed_when_the_limiter_is_unavailable(make_app) -> None:  # type: ignore[no-untyped-def]
    person = Person(make_app(redis_url="redis://127.0.0.1:1/0"))
    response = person.client.post(
        "/api/v1/auth/login", json={"email": person.email, "password": PASSWORD}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_rate_limiting_can_be_switched_off(make_app) -> None:  # type: ignore[no-untyped-def]
    person = Person(make_app(rate_limit_enabled=False))
    person.register()
    assert {person.login(password="Wrong-Password-1").status_code for _ in range(8)} == {401}


def test_write_endpoints_are_limited_per_user(
    me: Person, other: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import deps
    from app.core.rate_limit import Rule

    monkeypatch.setattr(deps, "WRITES_PER_USER", Rule("writes_user", 3, 60))
    codes = [me.patch("/me/settings", {"display_unit": "rial"}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    assert other.patch("/me/settings", {"display_unit": "rial"}).status_code == 200


# ------------------------------------------------------------------ settings
def test_settings_can_be_read_and_updated(me: Person) -> None:
    updated = me.data(
        me.patch("/me/settings", {"display_unit": "rial", "reminder_offsets": [1, 14, 14, 3]}), 200
    )
    assert updated == {"display_unit": "rial", "reminder_offsets": [14, 3, 1]}  # sorted, unique
    assert me.data(me.get("/me/settings"), 200) == updated
    assert me.patch("/me/settings", {}).status_code == 200  # nothing to change


@pytest.mark.parametrize(
    "body",
    [
        {"display_unit": "dollar"},
        {"reminder_offsets": [1, 2, 3, 4, 5, 6]},
        {"reminder_offsets": [-1]},
        {"reminder_offsets": [366]},
        {"reminder_offsets": ["x"]},
        {"unknown": 1},
    ],
)
def test_invalid_settings_are_rejected(me: Person, body: dict[str, object]) -> None:
    response = me.patch("/me/settings", body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert me.data(me.get("/me/settings"))["reminder_offsets"] == [7, 3, 0]


# ---------------------------------------------------------------- no leaks
def test_passwords_and_tokens_never_reach_the_logs(app: FastAPI) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    previous = logging.getLogger().level
    logging.getLogger().setLevel(logging.INFO)
    try:
        person = Person(app)
        person.register()
        person.login()
        refresh_token = person.refresh_cookie
        access_token = person.token
        person.refresh()
        person.login(password="Wrong-Password-1")
        person.get("/auth/me")
    finally:
        logging.getLogger().removeHandler(handler)
        logging.getLogger().setLevel(previous)
    output = stream.getvalue()
    assert PASSWORD not in output and "Wrong-Password-1" not in output
    assert refresh_token and refresh_token not in output
    assert access_token and access_token not in output
    assert person.email not in output
