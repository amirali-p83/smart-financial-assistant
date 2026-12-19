import logging

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.auth_schemas import (
    LoginRequest,
    MeView,
    RegisterRequest,
    SettingsView,
    TokenResponse,
    UserView,
)
from app.api.deps import (
    current_user,
    get_app_settings,
    get_auth_service,
    get_limiter,
    require_csrf_guard,
)
from app.api.schemas import ApiResponse, request_id_of, respond
from app.core.config import Settings
from app.core.errors import error_body
from app.core.rate_limit import (
    LOGIN_PER_EMAIL,
    LOGIN_PER_IP_EMAIL,
    REFRESH_PER_IP,
    REGISTER_PER_IP,
    RateLimiter,
    client_ip,
)
from app.domain.errors import Unauthenticated
from app.models import User
from app.services.auth import AuthService, IssuedTokens, normalize_email

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("app.auth")

REFRESH_COOKIE = "sfa_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"
# After a lost race with another tab the browser already holds the newer cookie: keep it.
KEEP_COOKIE_CODES = {"REFRESH_RACE"}


def _set_refresh_cookie(response: Response, settings: Settings, tokens: IssuedTokens) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=settings.refresh_token_days * 86400,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _token_response(auth: AuthService, tokens: IssuedTokens) -> TokenResponse:
    user = auth.session.get(User, tokens.user_id)
    assert user is not None  # noqa: S101 - just authenticated
    return TokenResponse(
        access_token=tokens.access_token,
        expires_in=tokens.expires_in,
        user=UserView.model_validate(user),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[UserView])
def register(
    body: RegisterRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_limiter),
    settings: Settings = Depends(get_app_settings),
) -> ApiResponse[UserView]:
    limiter.check(
        REGISTER_PER_IP, client_ip(request, settings.trusted_proxy_count), fail_closed=True
    )
    user = auth.register(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        business_name=body.business_name,
    )
    return respond(request, UserView.model_validate(user))


@router.post("/login", response_model=ApiResponse[TokenResponse])
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_limiter),
    settings: Settings = Depends(get_app_settings),
) -> ApiResponse[TokenResponse]:
    ip = client_ip(request, settings.trusted_proxy_count)
    email = normalize_email(body.email)
    limiter.check(LOGIN_PER_IP_EMAIL, f"{ip}|{email}", fail_closed=True)
    limiter.check(LOGIN_PER_EMAIL, email, fail_closed=True)
    tokens = auth.login(
        email=body.email, password=body.password, user_agent=request.headers.get("user-agent")
    )
    _set_refresh_cookie(response, settings, tokens)
    return respond(request, _token_response(auth, tokens))


@router.post(
    "/refresh",
    response_model=ApiResponse[TokenResponse],
    dependencies=[Depends(require_csrf_guard)],
)
def refresh(
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_limiter),
    settings: Settings = Depends(get_app_settings),
) -> ApiResponse[TokenResponse] | JSONResponse:
    limiter.check(
        REFRESH_PER_IP, client_ip(request, settings.trusted_proxy_count), fail_closed=True
    )
    cookie = request.cookies.get(REFRESH_COOKIE)
    try:
        if not cookie:
            raise Unauthenticated("نشست پیدا نشد. وارد شوید.", code="INVALID_REFRESH_TOKEN")
        tokens = auth.refresh(cookie, user_agent=request.headers.get("user-agent"))
    except Unauthenticated as exc:
        failure = JSONResponse(
            status_code=401,
            content=error_body(exc.code, exc.message, exc.details, request_id_of(request)),
            headers={"WWW-Authenticate": "Bearer"},
        )
        if exc.code not in KEEP_COOKIE_CODES:
            _clear_refresh_cookie(failure, settings)
        return failure
    _set_refresh_cookie(response, settings, tokens)
    return respond(request, _token_response(auth, tokens))


@router.post(
    "/logout",
    response_model=ApiResponse[dict[str, str]],
    dependencies=[Depends(require_csrf_guard)],
)
def logout(
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
) -> ApiResponse[dict[str, str]]:
    auth.logout(request.cookies.get(REFRESH_COOKIE))
    _clear_refresh_cookie(response, settings)
    return respond(request, {"status": "ok"})


@router.get("/me", response_model=ApiResponse[MeView])
def me(
    request: Request,
    user: User = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
) -> ApiResponse[MeView]:
    settings_row = auth.get_settings(user.id)
    return respond(
        request,
        MeView(
            user=UserView.model_validate(user), settings=SettingsView.model_validate(settings_row)
        ),
    )
