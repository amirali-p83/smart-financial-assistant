"""FastAPI dependencies: settings, authentication, service context, idempotency, rate limits."""

import uuid
from collections.abc import Callable
from datetime import datetime

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.schemas import request_id_of
from app.assistant import LLMProvider, SpeechProvider
from app.assistant.service import AssistantService
from app.core.config import Settings
from app.core.errors import BadRequestError, ForbiddenError
from app.core.rate_limit import WRITES_PER_USER, RateLimiter
from app.db.session import get_db
from app.domain.enums import Source
from app.domain.errors import Unauthenticated
from app.models import User
from app.services.auth import AuthService
from app.services.base import Context
from app.services.cheques import ChequeService
from app.services.debts import DebtService
from app.services.ledger import LedgerService
from app.services.reference import ReferenceService
from app.services.reminders import ReminderService
from app.services.reports import ReportService

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="BearerAuth")

CSRF_HEADER = "X-SFA-Client"
CSRF_HEADER_VALUE = "web"


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


def get_clock(request: Request) -> Callable[[], datetime]:
    clock: Callable[[], datetime] = request.app.state.clock
    return clock


def get_auth_service(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> AuthService:
    return AuthService(db, settings, clock=clock, hasher=request.app.state.hasher)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    auth: AuthService = Depends(get_auth_service),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthenticated()
    return auth.authenticate(credentials.credentials)


def get_ctx(
    request: Request,
    user: User = Depends(current_user),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> Context:
    return Context(user_id=user.id, request_id=request_id_of(request), clock=clock)


def write_rate_limit(
    user: User = Depends(current_user),
    limiter: RateLimiter = Depends(get_limiter),
) -> None:
    """Applied to every mutating authenticated endpoint (fails open if Redis is down)."""
    limiter.check(WRITES_PER_USER, str(user.id))


def idempotency_key(
    key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str:
    """Required on every money-affecting POST (docs/05-api-contract.md)."""
    if not key:
        raise BadRequestError(
            "هدر Idempotency-Key الزامی است.",
            code="IDEMPOTENCY_KEY_REQUIRED",
            details=[{"field": "Idempotency-Key", "issue": "missing"}],
        )
    return key


def require_csrf_guard(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Protects the cookie-authenticated endpoints (refresh/logout) against CSRF.

    Defence in depth on top of `SameSite=Strict`: a custom header that cross-site forms cannot
    send, and an `Origin` check whenever the browser provides one.
    """
    if request.headers.get(CSRF_HEADER) != CSRF_HEADER_VALUE:
        raise ForbiddenError(code="CSRF_HEADER_MISSING")
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        raise ForbiddenError(code="CSRF_ORIGIN_NOT_ALLOWED")


def reference_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> ReferenceService:
    return ReferenceService(db, ctx)


def ledger_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> LedgerService:
    return LedgerService(db, ctx)


def debt_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> DebtService:
    return DebtService(db, ctx)


def cheque_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> ChequeService:
    return ChequeService(db, ctx)


def report_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> ReportService:
    return ReportService(db, ctx)


def reminder_service(
    db: Session = Depends(get_db),
    ctx: Context = Depends(get_ctx),
) -> ReminderService:
    return ReminderService(db, ctx)


def assistant_service(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    clock: Callable[[], datetime] = Depends(get_clock),
) -> AssistantService:
    """Assistant pipeline with source=ASSISTANT so every write it triggers is
    traceable back to the assistant (audit trail, R-08)."""
    ctx = Context(
        user_id=user.id,
        source=Source.ASSISTANT,
        request_id=request_id_of(request),
        clock=clock,
    )
    llm: LLMProvider = request.app.state.llm
    speech: SpeechProvider = request.app.state.speech
    return AssistantService(
        db,
        ctx,
        llm=llm,
        speech=speech,
        reference=ReferenceService(db, ctx),
        ledger=LedgerService(db, ctx),
        debt=DebtService(db, ctx),
        cheque=ChequeService(db, ctx),
        reports=ReportService(db, ctx),
    )


def user_id_of(user: User = Depends(current_user)) -> uuid.UUID:
    return user.id
