import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import cheque_service, idempotency_key, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, VoidRequest, respond, respond_page
from app.domain.enums import ChequeDirection, ChequeStatus
from app.services.cheques import ChequeService
from app.services.schemas import ChequeResult, ChequeView, ClearCheque, CreateCheque

router = APIRouter(prefix="/cheques", tags=["cheques"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[ChequeView]])
def list_cheques(
    request: Request,
    direction: ChequeDirection | None = None,
    status: ChequeStatus | None = None,
    due_before: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[list[ChequeView]]:
    items = service.list_cheques(direction=direction, status=status, due_before=due_before)
    return respond_page(request, items, page=page, page_size=page_size)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[ChequeResult],
    dependencies=WRITE,
)
def create_cheque(
    body: CreateCheque,
    request: Request,
    key: str = Depends(idempotency_key),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[ChequeResult]:
    return respond(request, service.create_cheque(body, idempotency_key=key))


@router.get("/{cheque_id}", response_model=ApiResponse[ChequeView])
def get_cheque(
    cheque_id: uuid.UUID, request: Request, service: ChequeService = Depends(cheque_service)
) -> ApiResponse[ChequeView]:
    return respond(request, service.get_cheque(cheque_id))


@router.post("/{cheque_id}/clear", response_model=ApiResponse[ChequeResult], dependencies=WRITE)
def clear_cheque(
    cheque_id: uuid.UUID,
    body: ClearCheque,
    request: Request,
    key: str = Depends(idempotency_key),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[ChequeResult]:
    return respond(request, service.clear_cheque(cheque_id, body, idempotency_key=key))


@router.post("/{cheque_id}/bounce", response_model=ApiResponse[ChequeResult], dependencies=WRITE)
def bounce_cheque(
    cheque_id: uuid.UUID,
    request: Request,
    key: str = Depends(idempotency_key),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[ChequeResult]:
    return respond(request, service.bounce_cheque(cheque_id, idempotency_key=key))


@router.post("/{cheque_id}/cancel", response_model=ApiResponse[ChequeResult], dependencies=WRITE)
def cancel_cheque(
    cheque_id: uuid.UUID,
    request: Request,
    key: str = Depends(idempotency_key),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[ChequeResult]:
    return respond(request, service.cancel_cheque(cheque_id, idempotency_key=key))


@router.post(
    "/{cheque_id}/revert-clearing",
    response_model=ApiResponse[ChequeResult],
    dependencies=WRITE,
)
def revert_cheque_clearing(
    cheque_id: uuid.UUID,
    request: Request,
    body: VoidRequest | None = None,
    key: str = Depends(idempotency_key),
    service: ChequeService = Depends(cheque_service),
) -> ApiResponse[ChequeResult]:
    reason = body.reason if body else None
    return respond(request, service.revert_clearing(cheque_id, reason=reason, idempotency_key=key))
