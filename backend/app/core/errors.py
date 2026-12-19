"""Standard error model and exception handlers (docs/05-api-contract.md §5.1).

Every error response has the shape:
    {"error": {"code": ..., "message": <Persian text>, "details": [...], "request_id": ...}}

Handlers never echo user input and never expose internals for unexpected errors.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.errors import DomainError

logger = logging.getLogger("app.errors")


class AppError(Exception):
    """Base class for all expected (client-visible) errors."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    default_message: str = "خطای پیش‌بینی‌نشده‌ای رخ داد."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code or self.code)
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        self.details = details or []
        self.headers = headers or {}


class BadRequestError(AppError):
    status_code = 400
    code = "BAD_REQUEST"
    default_message = "درخواست نامعتبر است."


class UnauthenticatedError(AppError):
    status_code = 401
    code = "UNAUTHENTICATED"
    default_message = "برای ادامه باید وارد شوید."


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "اجازه دسترسی به این بخش را ندارید."


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "مورد درخواستی یافت نشد."


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"
    default_message = "درخواست با وضعیت فعلی تعارض دارد."


class BusinessRuleError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "اطلاعات واردشده معتبر نیست."


class RateLimitedError(AppError):
    status_code = 429
    code = "RATE_LIMITED"
    default_message = "تعداد درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید."


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "SERVICE_UNAVAILABLE"
    default_message = "سرویس موقتاً در دسترس نیست."


_HTTP_STATUS_CODES: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "درخواست نامعتبر است."),
    401: ("UNAUTHENTICATED", "برای ادامه باید وارد شوید."),
    403: ("FORBIDDEN", "اجازه دسترسی به این بخش را ندارید."),
    404: ("NOT_FOUND", "مورد درخواستی یافت نشد."),
    405: ("METHOD_NOT_ALLOWED", "این روش درخواست برای این آدرس مجاز نیست."),
    413: ("PAYLOAD_TOO_LARGE", "حجم درخواست بیش از حد مجاز است."),
    415: ("UNSUPPORTED_MEDIA_TYPE", "نوع محتوای ارسالی پشتیبانی نمی‌شود."),
}


def get_request_id(request: Request) -> str | None:
    value = request.scope.get("request_id")
    return value if isinstance(value, str) else None


def error_body(
    code: str,
    message: str,
    details: list[dict[str, Any]] | None,
    request_id: str | None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": request_id,
        }
    }


async def _handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - narrowing for mypy
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, exc.details, get_request_id(request)),
        headers=exc.headers,
    )


_DOMAIN_STATUS = {"rule": 422, "not_found": 404, "conflict": 409, "unauthenticated": 401}


async def _handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)  # noqa: S101
    status_code = _DOMAIN_STATUS.get(exc.kind, 422)
    return JSONResponse(
        status_code=status_code,
        content=error_body(exc.code, exc.message, exc.details, get_request_id(request)),
        headers={"WWW-Authenticate": "Bearer"} if status_code == 401 else None,
    )


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Only the field path and the error type are returned: never the submitted value.
    details = [
        {
            "field": ".".join(str(part) for part in error["loc"][1:]) or str(error["loc"][0]),
            "issue": str(error["type"]),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_body(
            "VALIDATION_ERROR",
            "اطلاعات ارسال‌شده معتبر نیست.",
            details,
            get_request_id(request),
        ),
    )


async def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code, message = _HTTP_STATUS_CODES.get(exc.status_code, ("HTTP_ERROR", "درخواست ناموفق بود."))
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code, message, None, get_request_id(request)),
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = get_request_id(request)
    # This handler runs in Starlette's outermost ServerErrorMiddleware, i.e. outside
    # RequestContextMiddleware: the contextvar is already reset and the response header
    # would be missing, so both are set explicitly here.
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        extra={"request_id": request_id, "error_type": type(exc).__name__},
    )
    return JSONResponse(
        status_code=500,
        content=error_body(
            "INTERNAL_ERROR",
            "خطای پیش‌بینی‌نشده‌ای رخ داد. لطفاً دوباره تلاش کنید.",
            None,
            request_id,
        ),
        headers={"X-Request-ID": request_id} if request_id else None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(DomainError, _handle_domain_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected_error)
