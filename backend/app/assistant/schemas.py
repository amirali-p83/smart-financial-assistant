"""API schemas for the assistant endpoints (docs/07 §7.2).

The preview is what the UI renders: a human-readable summary of the resolved
command plus the machine payload that will be executed on confirm. The
`status` field drives the UI flow:

  - `awaiting_confirmation`: payload is complete; show "تأیید / لغو"
  - `needs_clarification`: a field is ambiguous; show the question + options
  - `unknown`: the command was not understood; show examples
  - `query`: a read-only answer (no confirmation needed)
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.api.schemas import ApiModel


class AssistantCommandRequest(ApiModel):
    text: str


class AssistantAnswerRequest(ApiModel):
    """Reply to a clarification question (e.g. picking a party from the list)."""

    answer: str


class NameRef(BaseModel):
    """A resolved reference: id + display name."""

    model_config = ConfigDict(frozen=True)
    id: uuid.UUID
    name: str


class ClarificationOption(BaseModel):
    model_config = ConfigDict(frozen=True)
    label: str
    value: str


class AssistantPreview(BaseModel):
    model_config = ConfigDict(frozen=True)

    operation_id: uuid.UUID
    intent: str
    status: Literal[
        "awaiting_confirmation",
        "needs_clarification",
        "unknown",
        "query",
        "expired",
        "executed",
        "rejected",
        "failed",
    ]
    summary: str
    amount_toman: int | None = None
    amount_rial: int | None = None
    occurred_on: date | None = None
    occurred_on_jalali: str | None = None
    party: NameRef | None = None
    account: NameRef | None = None
    to_account: NameRef | None = None
    category: NameRef | None = None
    direction: str | None = None
    new_party_suggested: bool = False
    clarification_question: str | None = None
    clarification_options: list[ClarificationOption] = []
    # v0.7.2.10: how the client should collect the clarification answer —
    # "text" (default, the free-text box) or "date" (show the Jalali calendar).
    clarification_input: Literal["text", "date"] = "text"
    query_answer: str | None = None
    query_sources: list[str] = []
    result: dict[str, Any] | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None


class AssistantTranscriptResponse(BaseModel):
    model_config = ConfigDict(frozen=True)
    text: str
    language: str = "fa"
