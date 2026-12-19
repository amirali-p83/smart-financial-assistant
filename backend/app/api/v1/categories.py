import uuid

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import reference_service, write_rate_limit
from app.api.schemas import MAX_PAGE_SIZE, ApiResponse, respond, respond_page
from app.domain.enums import CategoryKind
from app.services.reference import ReferenceService
from app.services.schemas import CategoryView, CreateCategory, UpdateCategory

router = APIRouter(prefix="/categories", tags=["categories"])
WRITE = [Depends(write_rate_limit)]


@router.get("", response_model=ApiResponse[list[CategoryView]])
def list_categories(
    request: Request,
    kind: CategoryKind | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[list[CategoryView]]:
    return respond_page(request, service.list_categories(kind), page=page, page_size=page_size)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[CategoryView],
    dependencies=WRITE,
)
def create_category(
    body: CreateCategory, request: Request, service: ReferenceService = Depends(reference_service)
) -> ApiResponse[CategoryView]:
    return respond(request, service.create_category(body))


@router.patch("/{category_id}", response_model=ApiResponse[CategoryView], dependencies=WRITE)
def update_category(
    category_id: uuid.UUID,
    body: UpdateCategory,
    request: Request,
    service: ReferenceService = Depends(reference_service),
) -> ApiResponse[CategoryView]:
    return respond(request, service.update_category(category_id, body))
