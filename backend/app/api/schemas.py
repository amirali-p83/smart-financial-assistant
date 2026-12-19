"""Shared response envelope and pagination (docs/05-api-contract.md §5.1)."""

from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

MAX_PAGE_SIZE = 100
MAX_REPORT_DAYS = 1830  # about five years


class Meta(BaseModel):
    request_id: str | None = None
    page: int | None = None
    page_size: int | None = None
    total: int | None = None


class ApiResponse[T](BaseModel):
    data: T
    meta: Meta


class ApiModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, instances are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class VoidRequest(ApiModel):
    reason: str | None = Field(default=None, max_length=300)


def request_id_of(request: Request) -> str | None:
    value = request.scope.get("request_id")
    return value if isinstance(value, str) else None


def respond[T](request: Request, data: T) -> ApiResponse[T]:
    return ApiResponse(data=data, meta=Meta(request_id=request_id_of(request)))


def respond_page[T](
    request: Request, items: list[T], *, page: int, page_size: int, total: int | None = None
) -> ApiResponse[list[T]]:
    """Slice an already-fetched list (or wrap a page that was fetched with its total)."""
    if total is None:
        total = len(items)
        start = (page - 1) * page_size
        items = items[start : start + page_size]
    return ApiResponse(
        data=items,
        meta=Meta(request_id=request_id_of(request), page=page, page_size=page_size, total=total),
    )
