import uuid

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import reference_service, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, respond, respond_page
from app.services.reference import ReferenceService
from app.services.schemas import AccountView, CreateAccount, UpdateAccount

router = APIRouter(prefix="/accounts", tags=["accounts"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[AccountView]])
def list_accounts(
    request: Request,
    include_archived: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[list[AccountView]]:
    items = service.list_accounts(include_archived=include_archived)
    return respond_page(request, items, page=page, page_size=page_size)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[AccountView],
    dependencies=WRITE,
)
def create_account(
    body: CreateAccount, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[AccountView]:
    return respond(request, service.create_account(body))


@router.get("/{account_id}", response_model=ApiResponse[AccountView])
def get_account(
    account_id: uuid.UUID, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[AccountView]:
    return respond(request, service.get_account(account_id))


@router.patch("/{account_id}", response_model=ApiResponse[AccountView], dependencies=WRITE)
def update_account(
    account_id: uuid.UUID,
    body: UpdateAccount,
    request: Request,
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[AccountView]:
    return respond(request, service.update_account(account_id, body))


@router.post("/{account_id}/archive", response_model=ApiResponse[AccountView], dependencies=WRITE)
def archive_account(
    account_id: uuid.UUID, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[AccountView]:
    return respond(request, service.archive_account(account_id))
