"""Application factory."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.assistant import (
    ExternalLLMProvider,
    FakeLLMProvider,
    FakeSpeechProvider,
    FasterWhisperSpeechProvider,
    GroqSpeechProvider,
    LLMProvider,
    SpeechProvider,
    ViraSpeechProvider,
)
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.rate_limit import RateLimiter
from app.core.security import make_hasher
from app.db.session import create_db_engine, create_session_factory
from app.services.reminders import ReminderEngine

logger = logging.getLogger("app")

# In-process reminder scheduler (v0.7.2.5). The Celery worker+beat remains
# the production path, but most single-process installs (uvicorn only) never
# started it, so reminders/notifications silently never ran. This loop makes
# the feature work everywhere; runs are idempotent (UNIQUE constraints), so
# running BOTH the worker and this loop is harmless.
REMINDER_LOOP_INTERVAL_SECONDS = 15 * 60


async def _run_reminder_loop(session_factory, clock: Callable[[], datetime]) -> None:
    """Periodic reminder pass in the API process; failures never kill the loop."""
    while True:
        try:
            await asyncio.to_thread(
                lambda: ReminderEngine(session_factory, clock).schedule_all()
            )
            await asyncio.to_thread(lambda: ReminderEngine(session_factory, clock).send_due())
        except Exception:  # the loop must survive any DB hiccup
            logger.warning("reminder_loop_pass_failed", exc_info=True)
        await asyncio.sleep(REMINDER_LOOP_INTERVAL_SECONDS)


def create_app(
    settings: Settings | None = None, *, clock: Callable[[], datetime] | None = None
) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, include_exc_detail=settings.app_env == "development")

    engine = create_db_engine(settings.database_url)
    redis_client = redis.Redis.from_url(
        settings.redis_url, socket_connect_timeout=1, socket_timeout=1
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "startup",
            extra={"env": settings.app_env, "database": settings.safe_database_url},
        )
        # v0.7.2.5: reminders must work without a separate Celery worker —
        # schedule+send right at startup, then every 15 minutes in-process.
        reminder_task = asyncio.create_task(
            _run_reminder_loop(
                app.state.session_factory, app.state.clock
            )
        )
        logger.info(
            "reminder_loop_started interval_minutes=%d",
            REMINDER_LOOP_INTERVAL_SECONDS // 60,
        )
        yield
        reminder_task.cancel()
        redis_client.close()
        engine.dispose()
        logger.info("shutdown")

    app = FastAPI(
        title="دستیار مالی هوشمند",
        version="0.1.0",
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
        generate_unique_id_function=lambda route: (
            route.name
        ),  # clean operation ids for the TS client
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.redis = redis_client
    app.state.rate_limiter = RateLimiter(redis_client, enabled=settings.rate_limit_enabled)
    app.state.hasher = make_hasher(settings)
    app.state.clock = clock or (lambda: datetime.now(UTC))
    # Assistant providers: FakeLLMProvider/FakeSpeechProvider in the sandbox and CI;
    # an ExternalLLMProvider + real SpeechProvider in production (docs/07 §7.6).
    #
    # Speech priority: local faster-whisper (offline) → Groq → Vira → Fake stub.
    # The local model is the default recommendation: no key, no internet after
    # the first download, and immune to geo-blocking.
    if settings.whisper_model:
        speech: SpeechProvider = FasterWhisperSpeechProvider(
            model_size=settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            model_dir=settings.whisper_model_dir,
            cpu_threads=settings.whisper_cpu_threads,
        )
    elif settings.groq_api_key is not None:
        speech = GroqSpeechProvider(
            api_key=settings.groq_api_key.get_secret_value(),
            stt_url=settings.groq_stt_url,
            model=settings.groq_stt_model,
        )
    elif settings.ivira_api_key is not None:
        if not settings.ivira_stt_url:
            # The pre-v0.7.2 default endpoint never existed (the server served
            # the site's HTML page for it). Without a real URL the provider
            # would fail on every request, so warn loudly and use the stub.
            logger.warning(
                "ivira_api_key set but IVIRA_STT_URL missing — the v0.7.1 default "
                "endpoint (/partai/avanegar/short) does not exist on the server. "
                "Copy the POST endpoint from the آوانگار docs into IVIRA_STT_URL; "
                "falling back to FakeSpeechProvider until then."
            )
            speech = FakeSpeechProvider()
        else:
            speech = ViraSpeechProvider(
                api_key=settings.ivira_api_key.get_secret_value(),
                stt_url=settings.ivira_stt_url,
                auth_header=settings.ivira_auth_header,
                auth_scheme=settings.ivira_auth_scheme,
                file_field=settings.ivira_file_field,
                response_field=settings.ivira_response_field,
                max_polls=settings.ivira_max_polls,
                poll_interval=settings.ivira_poll_interval,
                timeout=settings.ivira_timeout,
            )
    else:
        speech = FakeSpeechProvider()

    # Text→command: an OpenAI-compatible chat endpoint if configured; else the
    # deterministic Fake stub (CI/dev). Local servers (Ollama/vLLM/LM Studio)
    # work without a key — hence llm_base_url alone is enough to opt in.
    if settings.llm_base_url and settings.llm_model:
        llm: LLMProvider = ExternalLLMProvider(
            api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else None,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            temperature=settings.llm_temperature,
        )
    else:
        llm = FakeLLMProvider()
    app.state.llm = llm
    app.state.speech = speech

    register_exception_handlers(app)
    app.include_router(api_router)

    # Added first => inner. RequestContextMiddleware is added last => outermost, so every
    # response (including CORS preflight and errors) carries X-Request-ID.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestContextMiddleware)
    return app
