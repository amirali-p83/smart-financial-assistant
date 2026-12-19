"""Application settings, loaded from environment variables / `.env`."""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

DEV_SECRET_KEY = "dev-only-insecure-secret-change-me-0123456789"  # noqa: S105 - dev default
DEV_DB_PASSWORD = "sfa_dev_password"  # noqa: S105 - documented development default
MIN_PRODUCTION_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    docs_enabled: bool = True

    database_url: str = f"postgresql+psycopg://sfa:{DEV_DB_PASSWORD}@localhost:5432/sfa"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: SecretStr = SecretStr(DEV_SECRET_KEY)
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # --- authentication (docs/adr/0006-auth-tokens.md)
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    refresh_cookie_secure: bool | None = None  # None → secure only in production
    # Argon2id cost (defaults follow the RFC 9106 "low memory" profile); tests lower them.
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536
    argon2_parallelism: int = 4
    # Number of reverse proxies in front of the API (Caddy = 1) whose X-Forwarded-For is trusted.
    trusted_proxy_count: int = 0
    rate_limit_enabled: bool = True

    # --- assistant speech-to-text via ivira.ai (آوانگار) — rewritten in v0.7.2
    # The real API (per the آوانگار docs): POST multipart to IVIRA_STT_URL with
    # a `gateway-token` header (raw token, no Bearer); the audio goes in the
    # `audio` form field. The POST either returns the transcript directly or
    # only a job id — in the latter case the provider polls
    # GET {IVIRA_STT_URL}/{id} until the text appears.
    # There is NO default endpoint: the old /partai/avanegar/short URL never
    # existed (the server answers it with the site's HTML page, which surfaced
    # as «پاسخ سرویس تبدیل صدا قابل خواندن نبود»). Copy the POST endpoint from
    # the docs page into IVIRA_STT_URL; without it the app logs a warning and
    # falls back to the Fake provider even when IVIRA_API_KEY is set.
    ivira_api_key: SecretStr | None = None
    ivira_stt_url: str | None = None  # required when IVIRA_API_KEY is set
    ivira_auth_header: str = "gateway-token"
    ivira_auth_scheme: str = ""  # "" → raw token; "Bearer" → "gateway-token: Bearer <k>"
    ivira_file_field: str = "audio"  # multipart field carrying the audio file
    ivira_response_field: str = "result"  # "text"/"transcript" are built-in fallbacks
    ivira_max_polls: int = 20  # GET {url}/{id} attempts when the POST returns only an id
    ivira_poll_interval: float = 1.5  # seconds between polls
    ivira_timeout: float = 30.0  # seconds per HTTP request (POST and each poll)

    # --- assistant speech-to-text via Groq (Whisper) — recommended provider
    # Free permanent tier (no credit card) at https://console.groq.com.
    # Provider priority: groq_api_key → GroqSpeechProvider; else ivira_api_key
    # → ViraSpeechProvider; else FakeSpeechProvider (dev/CI).
    groq_api_key: SecretStr | None = None
    groq_stt_url: str = "https://api.groq.com/openai/v1/audio/transcriptions"
    groq_stt_model: str = "whisper-large-v3-turbo"

    # --- assistant speech-to-text via local faster-whisper — offline default
    # Runs Whisper on the server's own CPU: no API key, no internet (after the
    # first model download), immune to geo-blocking. Sizes: tiny/base/small/
    # medium/large-v3. small ≈ 460MB download, good Persian accuracy, fast
    # enough on CPU for short commands. Speech priority: whisper_model →
    # local; else groq_api_key → Groq; else ivira_api_key → Vira; else Fake.
    whisper_model: str | None = None  # e.g. "small"
    whisper_model_dir: str | None = None  # where to cache model files
    whisper_device: str = "cpu"  # "cuda" if a GPU is present
    whisper_compute_type: str = "int8"  # int8 on CPU, float16 on GPU
    whisper_cpu_threads: int = 4  # CPU inference threads; physical core count ≈ fastest

    # --- assistant text→command via an external LLM (OpenAI-compatible)
    # Works with OpenAI, Groq, OpenRouter, Ollama, vLLM, LM Studio… any
    # /chat/completions endpoint. LLM_API_KEY may be empty for local servers.
    # If llm_base_url/llm_model are unset, the deterministic FakeLLMProvider
    # runs instead (CI/dev).
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None  # e.g. "https://api.groq.com/openai/v1"
    llm_model: str | None = None  # e.g. "llama-3.3-70b-versatile"
    llm_temperature: float = 0.0

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+psycopg://" + value[len(prefix) :]
        if not value.startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...)")
        return value

    @model_validator(mode="after")
    def _validate_environment(self) -> Self:
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain '*' (credentials are used)")
        if self.app_env == "production":
            secret = self.secret_key.get_secret_value()
            if secret == DEV_SECRET_KEY or len(secret) < MIN_PRODUCTION_SECRET_LENGTH:
                raise ValueError(
                    "SECRET_KEY must be a unique random value of at least 32 characters "
                    "in production"
                )
            if DEV_DB_PASSWORD in self.database_url:
                raise ValueError("DATABASE_URL uses the development password in production")
        return self

    @property
    def cookie_secure(self) -> bool:
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.app_env == "production"

    @property
    def safe_database_url(self) -> str:
        """Database URL with the password masked (safe for logs)."""
        return make_url(self.database_url).render_as_string(hide_password=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
