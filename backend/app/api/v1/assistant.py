"""Assistant API endpoints (docs/07 §7.2).

Every write intent is returned as a preview; nothing is committed until the
user calls `/confirm`. The `confirm` endpoint does NOT require an
`Idempotency-Key` header because it derives one internally from the operation's
`payload_hash` — confirming the same preview twice returns the same result.
"""

import uuid

from fastapi import APIRouter, Depends, File, Request, UploadFile, status

from app.api.deps import assistant_service, write_rate_limit
from app.api.schemas import ApiResponse, respond
from app.assistant.schemas import (
    AssistantAnswerRequest,
    AssistantCommandRequest,
    AssistantPreview,
    AssistantTranscriptResponse,
)
from app.assistant.service import AssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])
WRITE = [Depends(write_rate_limit)]


@router.post(
    "/transcribe",
    response_model=ApiResponse[AssistantTranscriptResponse],
    dependencies=WRITE,
)
def transcribe(
    request: Request,
    audio: UploadFile = File(...),
    service: AssistantService = Depends(assistant_service),
) -> ApiResponse[AssistantTranscriptResponse]:
    data = audio.file.read()
    transcript = service.transcribe(data, audio.content_type or "audio/webm")
    return respond(request, AssistantTranscriptResponse(text=transcript.text, language=transcript.language))


@router.post(
    "/commands",
    response_model=ApiResponse[AssistantPreview],
    dependencies=WRITE,
)
def post_command(
    body: AssistantCommandRequest,
    request: Request,
    service: AssistantService = Depends(assistant_service),
) -> ApiResponse[AssistantPreview]:
    return respond(request, service.parse(body.text))


@router.post(
    "/operations/{operation_id}/answer",
    response_model=ApiResponse[AssistantPreview],
    dependencies=WRITE,
)
def answer_operation(
    operation_id: uuid.UUID,
    body: AssistantAnswerRequest,
    request: Request,
    service: AssistantService = Depends(assistant_service),
) -> ApiResponse[AssistantPreview]:
    return respond(request, service.answer(operation_id, body.answer))


@router.post(
    "/operations/{operation_id}/confirm",
    response_model=ApiResponse[AssistantPreview],
    dependencies=WRITE,
)
def confirm_operation(
    operation_id: uuid.UUID,
    request: Request,
    service: AssistantService = Depends(assistant_service),
) -> ApiResponse[AssistantPreview]:
    return respond(request, service.confirm(operation_id))


@router.post(
    "/operations/{operation_id}/reject",
    response_model=ApiResponse[AssistantPreview],
    dependencies=WRITE,
)
def reject_operation(
    operation_id: uuid.UUID,
    request: Request,
    service: AssistantService = Depends(assistant_service),
) -> ApiResponse[AssistantPreview]:
    return respond(request, service.reject(operation_id))
