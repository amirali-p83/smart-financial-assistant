"""Domain errors: raised by services, independent of HTTP.

The API layer maps `kind` to a status code (rule → 422, not_found → 404, conflict → 409).
Codes are stable and listed in docs/05-api-contract.md.
"""

from typing import Any


class DomainError(Exception):
    kind: str = "rule"
    code: str = "VALIDATION_ERROR"
    default_message: str = "اطلاعات واردشده معتبر نیست."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        self.code = code or self.code
        self.message = message or self.default_message
        self.details = details or []
        super().__init__(self.code)


class RuleViolation(DomainError):
    """A business rule or validation failed (HTTP 422)."""

    kind = "rule"


class NotFound(DomainError):
    """The record does not exist for this user (HTTP 404). Same answer for other users' data."""

    kind = "not_found"
    code = "NOT_FOUND"
    default_message = "مورد درخواستی یافت نشد."


class Conflict(DomainError):
    """The request conflicts with the current state (HTTP 409)."""

    kind = "conflict"
    code = "CONFLICT"
    default_message = "درخواست با وضعیت فعلی تعارض دارد."


class Unauthenticated(DomainError):
    """Credentials or tokens are missing/invalid (HTTP 401)."""

    kind = "unauthenticated"
    code = "UNAUTHENTICATED"
    default_message = "برای ادامه باید وارد شوید."
