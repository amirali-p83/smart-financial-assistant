import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import debt_service, idempotency_key, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, VoidRequest, respond, respond_page
from app.domain.enums import DebtDirection, DebtStatus
from app.services.debts import DebtService
from app.services.schemas import CreateDebt, DebtDetail, DebtResult, DebtView, SettleDebt

router = APIRouter(prefix="/debts", tags=["debts"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[DebtView]])
def list_debts(
    request: Request,
    direction: DebtDirection | None = None,
    status: DebtStatus | None = None,
    party_id: uuid.UUID | None = None,
    due_before: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    service: DebtService = Depends(debt_service),
) -> ApiResponse[list[DebtView]]:
    items = service.list_debts(
        direction=direction, status=status, party_id=party_id, due_before=due_before
    )
    return respond_page(request, items, page=page, page_size=page_size)


@router.post(
    "",
    status_code=201,
    response_model=ApiResponse[DebtResult],
    dependencies=WRITE,
)
def create_debt(
    body: CreateDebt,
    request: Request,
    key: str = Depends(idempotency_key),
    service: DebtService = Depends(debt_service),
) -> ApiResponse[DebtResult]:
    return respond(request, service.create_debt(body, idempotency_key=key))


@router.get("/{debt_id}", response_model=ApiResponse[DebtDetail])
def get_debt(
    debt_id: uuid.UUID, request: Request, service: DebtService = Depends(debt_service)
) -> ApiResponse[DebtDetail]:
    return respond(request, service.get_debt_detail(debt_id))


@router.post(
    "/{debt_id}/settlements",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[DebtResult],
    dependencies=WRITE,
)
def settle_debt(
    debt_id: uuid.UUID,
    body: SettleDebt,
    request: Request,
    key: str = Depends(idempotency_key),
    service: DebtService = Depends(debt_service),
) -> ApiResponse[DebtResult]:
    return respond(request, service.settle_debt(debt_id, body, idempotency_key=key))


@router.post(
    "/{debt_id}/settlements/{settlement_id}/void",
    response_model=ApiResponse[DebtResult],
    dependencies=WRITE,
)
def void_settlement(
    debt_id: uuid.UUID,
    settlement_id: uuid.UUID,
    request: Request,
    body: VoidRequest | None = None,
    key: str = Depends(idempotency_key),
    service: DebtService = Depends(debt_service),
) -> ApiResponse[DebtResult]:
    reason = body.reason if body else None
    return respond(
        request,
        service.void_settlement(debt_id, settlement_id, reason=reason, idempotency_key=key),
    )


@router.post("/{debt_id}/cancel", response_model=ApiResponse[DebtResult], dependencies=WRITE)
def cancel_debt(
    debt_id: uuid.UUID,
    request: Request,
    key: str = Depends(idempotency_key),
    service: DebtService = Depends(debt_service),
) -> ApiResponse[DebtResult]:
    return respond(request, service.cancel_debt(debt_id, idempotency_key=key))
