import pytest
from pydantic import ValidationError

from app.core.config import DEV_SECRET_KEY, Settings

STRONG_SECRET = "x" * 40
PROD_DB = "postgresql://sfa:a-strong-prod-password@db:5432/sfa"


def production(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "production",
        "secret_key": STRONG_SECRET,
        "database_url": PROD_DB,
        **overrides,
    }
    return Settings(**values)  # type: ignore[arg-type]


def test_production_accepts_strong_configuration() -> None:
    assert production().app_env == "production"


def test_production_rejects_default_secret() -> None:
    with pytest.raises(ValidationError):
        production(secret_key=DEV_SECRET_KEY)


def test_production_rejects_short_secret() -> None:
    with pytest.raises(ValidationError):
        production(secret_key="short")


def test_production_rejects_dev_database_password() -> None:
    with pytest.raises(ValidationError):
        production(database_url="postgresql://sfa:sfa_dev_password@db:5432/sfa")


def test_wildcard_cors_is_rejected_everywhere() -> None:
    with pytest.raises(ValidationError):
        Settings(cors_origins=["*"])


def test_database_url_is_normalized_to_psycopg() -> None:
    assert production().database_url.startswith("postgresql+psycopg://")
    assert Settings(database_url="postgres://u:p@h/db").database_url.startswith(
        "postgresql+psycopg://"
    )


def test_non_postgres_database_url_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite:///x.db")


def test_cors_origins_accept_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, https://b.test")
    assert Settings().cors_origins == ["http://a.test", "https://b.test"]


def test_secrets_are_not_exposed_in_repr_or_safe_url() -> None:
    settings = production()
    assert STRONG_SECRET not in repr(settings)
    assert "a-strong-prod-password" not in settings.safe_database_url
