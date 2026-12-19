import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import idempotency_key, ledger_service, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, VoidRequest, respond, respond_page
from app.domain.enums import TransactionKind
from app.services.ledger import LedgerService
from app.services.schemas import (
    CreateTransaction,
    CreateTransfer,
    TransactionResult,
    TransactionView,
    UpdateTransactionDetails,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])
transfers_router = APIRouter(prefix="/transfers", tags=["transactions"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[TransactionView]])
def list_transactions(
    request: Request,
    kind: TransactionKind | None = None,
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    party_id: uuid.UUID | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    q: str | None = Query(None, max_length=120, description="جستجو در شرح تراکنش"),
    include_voided: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[list[TransactionView]]:
    result = service.list_transactions(
        kind=kind,
        account_id=account_id,
        category_id=category_id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
        search=q,
        include_voided=include_voided,
        page=page,
        page_size=page_size,
    )
    return respond_page(
        request, result.items, page=result.page, page_size=result.page_size, total=result.total
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[TransactionResult],
    dependencies=WRITE,
)
def create_transaction(
    body: CreateTransaction,
    request: Request,
    key: str = Depends(idempotency_key),
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[TransactionResult]:
    return respond(request, service.create_transaction(body, idempotency_key=key))


@router.get("/{transaction_id}", response_model=ApiResponse[TransactionView])
def get_transaction(
    transaction_id: uuid.UUID, request: Request, service: LedgerService = Depends(ledger_service)
) -> ApiResponse[TransactionView]:
    return respond(request, service.get_transaction(transaction_id))


@router.post(
    "/{transaction_id}/void", response_model=ApiResponse[TransactionResult], dependencies=WRITE
)
def void_transaction(
    transaction_id: uuid.UUID,
    request: Request,
    body: VoidRequest | None = None,
    key: str = Depends(idempotency_key),
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[TransactionResult]:
    reason = body.reason if body else None
    return respond(
        request, service.void_transaction(transaction_id, reason=reason, idempotency_key=key)
    )


@router.patch(
    "/{transaction_id}", response_model=ApiResponse[TransactionResult], dependencies=WRITE
)
def update_transaction_details(
    transaction_id: uuid.UUID,
    body: UpdateTransactionDetails,
    request: Request,
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[TransactionResult]:
    return respond(request, service.update_details(transaction_id, body))


@router.post(
    "/{transaction_id}/replace", response_model=ApiResponse[TransactionResult], dependencies=WRITE
)
def replace_transaction(
    transaction_id: uuid.UUID,
    body: CreateTransaction,
    request: Request,
    key: str = Depends(idempotency_key),
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[TransactionResult]:
    return respond(request, service.replace_transaction(transaction_id, body, idempotency_key=key))


@transfers_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[TransactionResult],
    dependencies=WRITE,
)
def create_transfer(
    body: CreateTransfer,
    request: Request,
    key: str = Depends(idempotency_key),
    service: LedgerService = Depends(ledger_service),
) -> ApiResponse[TransactionResult]:
    return respond(request, service.create_transfer(body, idempotency_key=key))
