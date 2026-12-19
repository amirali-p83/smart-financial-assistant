import logging
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import ApiResponse, Meta
from app.core.errors import ServiceUnavailableError, get_request_id
from app.db.session import get_db

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger("app.health")


class LiveStatus(BaseModel):
    status: Literal["ok"]


class ReadyStatus(BaseModel):
    status: Literal["ok"]
    checks: dict[str, Literal["ok"]]


@router.get("/live", response_model=ApiResponse[LiveStatus])
def live(request: Request) -> ApiResponse[LiveStatus]:
    """Process is up. Does not touch any dependency."""
    return ApiResponse(data=LiveStatus(status="ok"), meta=Meta(request_id=get_request_id(request)))


@router.get("/ready", response_model=ApiResponse[ReadyStatus])
def ready(request: Request, db: Session = Depends(get_db)) -> ApiResponse[ReadyStatus]:
    """Dependencies (PostgreSQL, Redis) are reachable. Never returns error messages."""
    failed: list[dict[str, str]] = []

    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning(
            "readiness_check_failed",
            extra={"component": "database", "error_type": type(exc).__name__},
        )
        failed.append({"component": "database", "status": "down"})

    try:
        request.app.state.redis.ping()
    except Exception as exc:
        logger.warning(
            "readiness_check_failed", extra={"component": "redis", "error_type": type(exc).__name__}
        )
        failed.append({"component": "redis", "status": "down"})

    if failed:
        raise ServiceUnavailableError(details=failed)

    return ApiResponse(
        data=ReadyStatus(status="ok", checks={"database": "ok", "redis": "ok"}),
        meta=Meta(request_id=get_request_id(request)),
    )
