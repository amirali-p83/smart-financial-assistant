import uuid

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import reference_service, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, respond, respond_page
from app.domain.enums import PartyType
from app.services.reference import ReferenceService
from app.services.schemas import CreateParty, PartyDetail, PartyView, UpdateParty

router = APIRouter(prefix="/parties", tags=["parties"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[PartyView]])
def list_parties(
    request: Request,
    type: PartyType | None = None,
    include_archived: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[list[PartyView]]:
    items = service.list_parties(party_type=type, include_archived=include_archived)
    return respond_page(request, items, page=page, page_size=page_size)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[PartyView],
    dependencies=WRITE,
)
def create_party(
    body: CreateParty, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[PartyView]:
    return respond(request, service.create_party(body))


@router.get("/{party_id}", response_model=ApiResponse[PartyDetail])
def get_party(
    party_id: uuid.UUID, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[PartyDetail]:
    return respond(request, service.get_party_detail(party_id))


@router.patch("/{party_id}", response_model=ApiResponse[PartyView], dependencies=WRITE)
def update_party(
    party_id: uuid.UUID,
    body: UpdateParty,
    request: Request,
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[PartyView]:
    return respond(request, service.update_party(party_id, body))


@router.post("/{party_id}/archive", response_model=ApiResponse[PartyView], dependencies=WRITE)
def archive_party(
    party_id: uuid.UUID, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[PartyView]:
    return respond(request, service.archive_party(party_id))
