"""AssistantService: orchestrates the full assistant pipeline (docs/07 §7.2).

The LLM is a suggester; this service does all the real work:
  1. build a read-only `ParseContext` (names only — no balances) for the LLM
  2. call `LLMProvider.parse_command` → `ParsedCommand` (raw fields)
  3. resolve raw fields deterministically: amount_parser, date_parser, matching
  4. validate the resolved payload with the same Pydantic schemas the API uses
  5. store an `awaiting_confirmation` AssistantOperation with `payload_hash`
  6. on `confirm`: re-validate, route to the right financial service with an
     Idempotency-Key derived from the payload_hash, store the result
  7. on `reject`: mark rejected
  8. on `answer`: resolve the pending clarification field, re-validate, re-hash

Nothing is ever written to the ledger without an explicit `confirm`, and a
preview older than `ASSISTANT_OPERATION_TTL_SECONDS` (10 min) cannot be confirmed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.amount_parser import AmountParseError, parse_amount_to_rial
from app.assistant.date_parser import DateParseError, parse_date_to_gregorian
from app.assistant.matching import MatchResult, match_name
from app.assistant.normalizer import normalize_persian
from app.assistant.providers import (
    LLMProvider,
    ParseContext,
    ParsedCommand,
    SpeechProvider,
    TranscribeError,
    Transcript,
)
from app.assistant.schemas import (
    AssistantPreview,
    ClarificationOption,
    NameRef,
)
from app.core.errors import ServiceUnavailableError
from app.domain.enums import (
    CategoryKind,
    ChequeDirection,
    DebtDirection,
    PartyType,
    TransactionKind,
)
from app.domain.errors import DomainError, NotFound, RuleViolation
from app.domain.jalali import format_jalali
from app.domain.money import format_toman
from app.models.assistant import ASSISTANT_OPERATION_TTL_SECONDS, AssistantOperation
from app.services.base import Context, ServiceBase
from app.services.cheques import ChequeService
from app.services.debts import DebtService
from app.services.ledger import LedgerService
from app.services.reference import ReferenceService
from app.services.reports import ReportService
from app.services.schemas import (
    CreateCheque,
    CreateDebt,
    CreateParty,
    CreateTransaction,
    CreateTransfer,
    SettleDebt,
)

logger = logging.getLogger("app.assistant")


@dataclass(frozen=True)
class ClarificationState:
    """Stored on the operation's payload when a field needs the user's pick."""

    field: str  # "party" | "account" | "category" | "amount" | "date" | "direction" | "to_account"
    question: str
    options: tuple[ClarificationOption, ...] = ()
    answers: tuple[str, ...] = ()  # v0.7.2.3: prior chained answers (party → date)
    # v0.7.2.10: hint for the client UI ("text" box or Jalali "date" picker).
    input_type: str = "text"


class AssistantError(DomainError):
    pass


class AssistantService(ServiceBase):
    def __init__(
        self,
        session: Session,
        ctx: Context,
        *,
        llm: LLMProvider,
        speech: SpeechProvider,
        reference: ReferenceService,
        ledger: LedgerService,
        debt: DebtService,
        cheque: ChequeService,
        reports: ReportService,
    ) -> None:
        super().__init__(session, ctx)
        self._llm = llm
        self._speech = speech
        self._reference = reference
        self._ledger = ledger
        self._debt = debt
        self._cheque = cheque
        self._reports = reports

    # ------------------------------------------------------------------ public API
    def parse(self, text: str) -> AssistantPreview:
        """Parse a user command into a preview (awaiting_confirmation or needs_clarification)."""
        raw_text = text.strip()
        if not raw_text:
            raise RuleViolation("فرمان خالی است.", code="VALIDATION_ERROR")

        self._set_user_context()
        context = self._build_parse_context()
        parsed = self._llm.parse_command(raw_text, context)

        if parsed.intent == "unknown":
            preview = self._store_unknown(raw_text, parsed)
            self.session.commit()
            return preview

        if parsed.intent == "query":
            preview = self._handle_query(raw_text, parsed)
            self.session.commit()
            return preview

        resolved = self._resolve_fields(parsed, context)
        if resolved.clarification:
            preview = self._store_clarification(raw_text, parsed, resolved)
            self.session.commit()
            return preview

        payload = self._build_payload(parsed, resolved)
        preview = self._make_preview(parsed, resolved, payload)
        self._store_operation(raw_text, parsed, payload, preview, status="awaiting_confirmation")
        self.session.commit()
        return preview

    def answer(self, operation_id: uuid.UUID, answer_text: str) -> AssistantPreview:
        """Resolve a clarification question with the user's answer."""
        self._set_user_context()
        op = self._load_operation(operation_id)
        if op.status != "needs_clarification":
            raise AssistantError(
                "این عملیات در انتظار پاسخ نیست.", code="ASSISTANT_NOT_AWAITING_ANSWER"
            )
        if self._is_expired(op):
            self._mark_expired(op)
            raise AssistantError("پیش‌نمایش منقضی شده است.", code="ASSISTANT_EXPIRED")

        pending = op.payload.get("_pending") if op.payload else None
        if not pending:
            raise AssistantError("سؤال تکمیلی پیدا نشد.", code="ASSISTANT_NO_CLARIFICATION")

        context = self._build_parse_context()
        # v0.7.2.3: chained questions (cheque: party → date). Previous answers
        # live in _pending["answers"]; without them the second answer would
        # re-parse the original text and the party would be lost again.
        answers: list[str] = list(pending.get("answers", []))
        answers.append(answer_text)

        # A bare answer like «شرکت میهن» or «۲۵ آذر» has no preposition, so
        # the party/date extractors may miss it. Try the raw merge first (it
        # preserves normal sentence answers like «بله» or «حساب صندوق»);
        # only when the pending field is still missing, re-parse with the
        # answer wrapped in a natural frame.
        field = pending.get("field", "")

        def _resolve_with(candidate_text: str, *, is_framed: bool = False) -> tuple[ParsedCommand, _Resolved]:
            parsed = self._llm.parse_command(candidate_text, context)
            # prior chained answers must survive even if this round's wording
            # swallowed them (e.g. a second «برای …» re-latching the party).
            # v0.7.2.8: ParsedCommand is a frozen dataclass — the old direct
            # assignment crashed with FrozenInstanceError and the user saw
            # «خطای پیش‌بینی‌نشده‌ای رخ داد» on every clarified command.
            recovered_party = self._party_from_answers(answers[:-1], context)
            # v0.7.2.8: in the FRAMED round the pending field's answer is
            # wrapped («به تاریخ ۲۵ آذر ۱۴۰۵»); a party recovered from earlier
            # answers outranks whatever the regex scraped out of that frame —
            # e.g. it must not let «آذر» (from the date) become the party.
            if recovered_party and (not parsed.party_text or (is_framed and field != "party")):
                parsed = replace(parsed, party_text=recovered_party)
            # v0.7.2.5: a direction answer (payable/receivable) from the
            # clarification options never appears in the raw text — carry it
            # onto the parse result directly.
            if field == "direction" and answer_text.strip() in ("payable", "receivable"):
                parsed = replace(parsed, direction=answer_text.strip())
            return parsed, self._resolve_fields(parsed, context)

        parsed, resolved = _resolve_with(" ".join([op.raw_text, *answers]))
        if resolved.clarification and resolved.clarification.field == field:
            framed = f"برای {answer_text}" if field == "party" else f"به تاریخ {answer_text}"
            parsed, resolved = _resolve_with(
                " ".join([op.raw_text, *answers[:-1], framed]), is_framed=True
            )

        if resolved.clarification:
            # rebuild with the accumulated answers attached (frozen dataclass)
            c = resolved.clarification
            resolved.clarification = ClarificationState(
                field=c.field,
                question=c.question,
                options=c.options,
                answers=tuple(answers),
                input_type=c.input_type,  # v0.7.2.10: keep the date-picker hint
            )
            # v0.7.2.8: _update_clarification only flushes — without a commit
            # the stored answer was rolled back at the end of the request, so
            # the NEXT answer in the chain re-parsed from the ORIGINAL text
            # and earlier answers (party name, …) were silently lost.
            preview = self._update_clarification(op, parsed, resolved)
            self.session.commit()
            return preview

        payload = self._build_payload(parsed, resolved)
        preview = self._make_preview(parsed, resolved, payload)
        self._update_operation(op, parsed, payload, preview, status="awaiting_confirmation")
        self.session.commit()
        return preview

    def _party_from_answers(self, prior_answers: list[str], context: ParseContext) -> str:
        """Recover a party name from earlier chained answers («شرکت میهن»)."""
        for ans in reversed(prior_answers):
            cand = normalize_persian(ans).strip()
            # frame it so _extract_party_text's «برای X» pattern applies
            m = re.search(r"برای\s+(.+?)(?:\s+(?:به|با|در|از)\s|[,.;]|$)", f"برای {cand}")
            if m:
                name = m.group(1).strip().rstrip("،.")
                if name:
                    return name
            # or it may exactly match a known party
            for _pid, pname, _ptype in context.parties:
                if normalize_persian(pname) == cand:
                    return pname
        return ""

    def confirm(self, operation_id: uuid.UUID) -> AssistantPreview:
        """Execute the confirmed payload through the financial services."""
        self._set_user_context()
        op = self._load_operation(operation_id)
        if op.status == "executed":
            return self._preview_from_operation(op)
        if op.status != "awaiting_confirmation":
            raise AssistantError("این عملیات قابل تأیید نیست.", code="ASSISTANT_NOT_CONFIRMABLE")
        if self._is_expired(op):
            self._mark_expired(op)
            raise AssistantError("پیش‌نمایش منقضی شده است.", code="ASSISTANT_EXPIRED")

        payload = op.payload or {}
        payload.pop("_pending", None)
        idem_key = f"assistant:{op.payload_hash}"

        try:
            result = self._execute(op.intent, payload, idem_key)
        except DomainError as exc:
            op.status = "failed"
            op.error_message = exc.message
            self.session.flush()
            raise

        op.status = "executed"
        op.confirmed_at = self.now()
        op.executed_at = self.now()
        op.result = {"kind": op.intent, "data": _json_safe(result)}
        self.session.flush()
        self.session.commit()
        return self._preview_from_operation(op)

    def reject(self, operation_id: uuid.UUID) -> AssistantPreview:
        self._set_user_context()
        op = self._load_operation(operation_id)
        if op.status not in ("awaiting_confirmation", "needs_clarification"):
            raise AssistantError("این عملیات قابل لغو نیست.", code="ASSISTANT_NOT_REJECTABLE")
        op.status = "rejected"
        self.session.flush()
        self.session.commit()
        return self._preview_from_operation(op)

    def transcribe(self, audio: bytes, mime: str) -> Transcript:
        if not audio:
            raise RuleViolation("فایل صوتی خالی است.", code="VALIDATION_ERROR")
        try:
            return self._speech.transcribe(audio, mime)
        except TranscribeError as exc:
            # downstream STT failure (network, HTTP error, empty transcript) → 503
            raise ServiceUnavailableError(
                exc.args[0] if exc.args else "سرویس تبدیل صدا در دسترس نیست.",
                code="ASR_UNAVAILABLE",
            ) from exc

    # ------------------------------------------------------------------ internals
    def _build_parse_context(self) -> ParseContext:
        accounts_raw = self._reference.list_accounts()
        parties_raw = self._reference.list_parties()
        cats_income = self._reference.list_categories(kind=CategoryKind.INCOME)
        cats_expense = self._reference.list_categories(kind=CategoryKind.EXPENSE)
        return ParseContext(
            accounts=tuple((str(a.id), a.name) for a in accounts_raw),
            parties=tuple((str(p.id), p.name, p.type.value) for p in parties_raw),
            categories_income=tuple((str(c.id), c.name) for c in cats_income),
            categories_expense=tuple((str(c.id), c.name) for c in cats_expense),
        )

    @dataclass
    class _Resolved:
        amount_rial: int | None = None
        amount_error: str = ""
        occurred_on: Any = None
        date_error: str = ""
        party: MatchResult = None  # type: ignore[assignment]
        account: MatchResult = None  # type: ignore[assignment]
        to_account: MatchResult = None  # type: ignore[assignment]
        category: MatchResult = None  # type: ignore[assignment]
        direction: str = ""
        cheque_number: str = ""
        bank_name: str = ""
        clarification: ClarificationState | None = None

    def _resolve_fields(self, parsed: ParsedCommand, context: ParseContext) -> _Resolved:
        r = self._Resolved(
            direction=parsed.direction,
            cheque_number=parsed.cheque_number,
            bank_name=parsed.bank_name,
        )

        # amount
        if parsed.amount_text:
            try:
                r.amount_rial = parse_amount_to_rial(parsed.amount_text)
            except AmountParseError as exc:
                r.amount_error = exc.message

        # date
        if parsed.date_text:
            try:
                r.occurred_on = parse_date_to_gregorian(parsed.date_text, today=self.today())
            except DateParseError as exc:
                r.date_error = exc.message

        # party
        if parsed.party_text:
            r.party = match_name(
                parsed.party_text,
                [(str(p_id), p_name) for p_id, p_name, _ in context.parties],
                suggest_create=True,
            )
            if r.party.needs_clarification:
                r.clarification = ClarificationState(
                    field="party",
                    question=r.party.question,
                    options=tuple(
                        ClarificationOption(label=o.name, value=o.name) for o in r.party.options
                    ),
                )
                return r

        # account
        if parsed.account_text:
            r.account = match_name(parsed.account_text, list(context.accounts))
            if r.account.needs_clarification:
                r.clarification = ClarificationState(
                    field="account",
                    question=r.account.question,
                    options=tuple(
                        ClarificationOption(label=o.name, value=o.name) for o in r.account.options
                    ),
                )
                return r

        # to_account (transfers)
        if parsed.to_account_text:
            r.to_account = match_name(parsed.to_account_text, list(context.accounts))
            if r.to_account and r.to_account.needs_clarification:
                r.clarification = ClarificationState(
                    field="to_account",
                    question=r.to_account.question,
                    options=tuple(
                        ClarificationOption(label=o.name, value=o.name)
                        for o in r.to_account.options
                    ),
                )
                return r

        # category
        if parsed.category_text:
            kind = CategoryKind.INCOME if parsed.intent == "create_income" else CategoryKind.EXPENSE
            cats = (
                context.categories_income
                if kind == CategoryKind.INCOME
                else context.categories_expense
            )
            r.category = match_name(parsed.category_text, list(cats))
            if r.category and r.category.needs_clarification:
                r.clarification = ClarificationState(
                    field="category",
                    question=r.category.question,
                    options=tuple(
                        ClarificationOption(label=o.name, value=o.name) for o in r.category.options
                    ),
                )
                return r

        # --- unresolvable amount / date: ask instead of building a broken payload
        if r.amount_error:
            r.clarification = ClarificationState(
                field="amount",
                question=f"مبلغ را متوجه نشدم ({r.amount_error}). مبلغ را به تومان بنویسید:",
            )
            return r
        if r.date_error:
            r.clarification = ClarificationState(
                field="date",
                question=f"تاریخ را متوجه نشدم ({r.date_error}). تاریخ را از تقویم انتخاب کنید:",
                input_type="date",
            )
            return r

        # --- v0.7.2.10: income/expense without a recognized category used to
        # carry category_id=UUID(int=0) into the payload and die at confirm
        # with a raw NotFound («خطای پیش‌بینی‌نشده» on the phone). Fall back to
        # the seeded «سایر هزینه‌ها» / «سایر درآمدها» category; only if that
        # category is missing entirely (user deleted it) ask for one.
        if parsed.intent in ("create_income", "create_expense") and not (
            r.category and r.category.resolved_id
        ):
            fallback_name = (
                "سایر درآمدها" if parsed.intent == "create_income" else "سایر هزینه‌ها"
            )
            cats = (
                context.categories_income
                if parsed.intent == "create_income"
                else context.categories_expense
            )
            fallback_id = next((cid for cid, cname in cats if cname == fallback_name), None)
            if fallback_id:
                r.category = match_name(fallback_name, list(cats))
            else:
                r.clarification = ClarificationState(
                    field="category",
                    question="این تراکنش در کدام دسته ثبت شود؟",
                    options=tuple(
                        ClarificationOption(label=name, value=name) for _cid, name in cats[:5]
                    ),
                )
                return r

        # --- required account missing (income/expense/transfer/settle): a fresh
        # install has no accounts yet — UUID(int=0) would die at confirm with a
        # raw NotFound. Ask which account, or tell the user to create one.
        needs_account = parsed.intent in (
            "create_income",
            "create_expense",
            "create_transfer",
            "settle_debt",
        )
        has_account = bool(r.account and r.account.resolved_id)
        if needs_account and not has_account:
            if not context.accounts:
                r.clarification = ClarificationState(
                    field="account",
                    question=(
                        "هنوز هیچ حسابی ثبت نشده است. اول از صفحه‌ی «حساب‌ها» یک حساب بسازید"
                        " (مثلاً صندوق یا بانک)، بعد این فرمان را دوباره بفرستید."
                    ),
                )
                return r
            r.clarification = ClarificationState(
                field="account",
                question="این عملیات روی کدام حساب ثبت شود؟",
                options=tuple(
                    ClarificationOption(label=name, value=name) for _aid, name in context.accounts[:5]
                ),
            )
            return r

        # --- v0.7.2.5: a debt without a direction is ambiguous — payable vs
        # receivable move money in OPPOSITE directions, so never guess. Ask
        # with two one-tap options («برای شرکت میهن ۵ میلیون بدهی ثبت کن»).
        if parsed.intent == "create_debt" and not r.direction:
            r.clarification = ClarificationState(
                field="direction",
                question=(
                    "این مبلغ بدهی شماست (پرداختنی) یا طلب شما از او (دریافتنی)؟"
                ),
                options=(
                    ClarificationOption(label="بدهی من است (پرداختنی)", value="payable"),
                    ClarificationOption(label="طلب من است (دریافتنی)", value="receivable"),
                ),
            )
            return r

        # --- v0.7.2.5: a debt also needs a party — «۵ میلیون بدهکارم» alone
        # used to hit party_id=UUID(0) and die at confirm with a raw NotFound.
        if parsed.intent == "create_debt" and not parsed.party_text and not (
            r.party and r.party.resolved_id
        ):
            options = tuple(
                ClarificationOption(label=name, value=name)
                for _pid, name, _ptype in context.parties[:5]
            )
            r.clarification = ClarificationState(
                field="party",
                question=(
                    "این بدهی/مطالبه مربوط به چه شخص یا شرکتی است؟ نام طرف حساب را"
                    " بنویسید (مثال: علی رضایی):"
                ),
                options=options,
            )
            return r

        # --- cheque without a real amount (counter bug residue / typo): ask
        if parsed.intent == "create_cheque" and not r.amount_rial:
            r.clarification = ClarificationState(
                field="amount",
                question="مبلغ چک را متوجه نشدم. مبلغ را به تومان بنویسید (مثال: ۵ میلیون تومان):",
            )
            return r

        # --- v0.7.2.3: a cheque needs amount, party AND due date — never
        # silently default any of them. «۲۰ میلیون تومان چک ثبت کن» with no
        # name/date used to register due_date=today and party_id=UUID(0).
        # Ask party first, then date (one question at a time so the UI box
        # stays simple); match_name suggests creating a new party when the
        # answer names someone unknown.
        if parsed.intent == "create_cheque":
            if not parsed.party_text and not (r.party and r.party.resolved_id):
                options = tuple(
                    ClarificationOption(label=name, value=name)
                    for _pid, name, _ptype in context.parties[:5]
                )
                r.clarification = ClarificationState(
                    field="party",
                    question=(
                        "این چک برای چه شخص یا شرکتی است؟ نام طرف حساب را بنویسید"
                        " (مثال: شرکت میهن):"
                    ),
                    options=options,
                )
                return r
            if not r.occurred_on:
                r.clarification = ClarificationState(
                    field="date",
                    question="سررسید چک چه روزی است؟ تاریخ را از تقویم انتخاب کنید:",
                    input_type="date",
                )
                return r

        return r

    def _build_payload(self, parsed: ParsedCommand, r: _Resolved) -> dict[str, Any]:
        """Build the validated payload dict for the intent."""
        intent = parsed.intent
        payload: dict[str, Any] = {"intent": intent}

        if intent in ("create_income", "create_expense"):
            kind = TransactionKind.INCOME if intent == "create_income" else TransactionKind.EXPENSE
            cmd = CreateTransaction(
                kind=kind,
                amount_rial=r.amount_rial or 0,
                account_id=uuid.UUID(r.account.resolved_id)
                if r.account and r.account.resolved_id
                else uuid.UUID(int=0),
                category_id=uuid.UUID(r.category.resolved_id)
                if r.category and r.category.resolved_id
                else uuid.UUID(int=0),
                occurred_on=r.occurred_on or self.today(),
                party_id=uuid.UUID(r.party.resolved_id)
                if r.party and r.party.resolved_id
                else None,
                description=parsed.description or None,
            )
            payload["command"] = cmd.model_dump(mode="json")

        elif intent == "create_transfer":
            cmd = CreateTransfer(
                from_account_id=uuid.UUID(r.account.resolved_id)
                if r.account and r.account.resolved_id
                else uuid.UUID(int=0),
                to_account_id=uuid.UUID(r.to_account.resolved_id)
                if r.to_account and r.to_account.resolved_id
                else uuid.UUID(int=0),
                amount_rial=r.amount_rial or 0,
                occurred_on=r.occurred_on or self.today(),
                description=parsed.description or None,
            )
            payload["command"] = cmd.model_dump(mode="json")

        elif intent == "create_debt":
            direction = (
                DebtDirection.PAYABLE if r.direction == "payable" else DebtDirection.RECEIVABLE
            )
            cmd = CreateDebt(
                party_id=uuid.UUID(r.party.resolved_id)
                if r.party and r.party.resolved_id
                else uuid.UUID(int=0),
                direction=direction,
                amount_rial=r.amount_rial or 0,
                issued_on=r.occurred_on or self.today(),
                description=parsed.description or None,
            )
            payload["command"] = cmd.model_dump(mode="json")
            # v0.7.2.8: mirror the cheque path — carry the name so confirm can
            # auto-create the party (fixes the 404 for «… از مریم طلب دارم»).
            if r.party and r.party.suggest_create and not r.party.resolved_id:
                payload["new_party_name"] = parsed.party_text

        elif intent == "settle_debt":
            payload["command"] = {
                "party_id": r.party.resolved_id if r.party else None,
                "amount_rial": r.amount_rial,
                "account_id": r.account.resolved_id if r.account else None,
                "paid_on": (r.occurred_on or self.today()).isoformat(),
            }

        elif intent == "create_cheque":
            direction = (
                ChequeDirection.ISSUED if r.direction == "issued" else ChequeDirection.RECEIVED
            )
            # v0.7.2.3: a cheque without a resolvable party must never reach
            # the payload (UUID(0) dies at confirm). _resolve_fields asks
            # first; this assert guards the path for future intents.
            if not (r.party and r.party.resolved_id) and not (
                r.party and r.party.suggest_create and parsed.party_text
            ):
                raise AssistantError(
                    "طرف حساب چک مشخص نیست.", code="ASSISTANT_CHEQUE_PARTY_MISSING"
                )
            cmd = CreateCheque(
                direction=direction,
                party_id=uuid.UUID(r.party.resolved_id)
                if r.party and r.party.resolved_id
                else uuid.UUID(int=0),
                cheque_number=r.cheque_number or "نامشخص",
                bank_name=r.bank_name or "نامشخص",
                amount_rial=r.amount_rial or 0,
                due_date=r.occurred_on or self.today(),
                description=parsed.description or None,
            )
            payload["command"] = cmd.model_dump(mode="json")
            # suggest_create with no resolved id → create the party on confirm
            if r.party and r.party.suggest_create and not r.party.resolved_id:
                payload["new_party_name"] = parsed.party_text

        return payload

    def _make_preview(
        self, parsed: ParsedCommand, r: _Resolved, payload: dict[str, Any]
    ) -> AssistantPreview:
        summary = self._summarize(parsed, r)
        party_ref = (
            NameRef(
                id=uuid.UUID(r.party.resolved_id), name=self._name_of_party(r.party.resolved_id)
            )
            if r.party and r.party.resolved_id
            else None
        )
        acct_ref = (
            NameRef(
                id=uuid.UUID(r.account.resolved_id),
                name=self._name_of_account(r.account.resolved_id),
            )
            if r.account and r.account.resolved_id
            else None
        )
        to_acct_ref = (
            NameRef(
                id=uuid.UUID(r.to_account.resolved_id),
                name=self._name_of_account(r.to_account.resolved_id),
            )
            if r.to_account and r.to_account.resolved_id
            else None
        )
        cat_ref = (
            NameRef(
                id=uuid.UUID(r.category.resolved_id),
                name=self._name_of_category(r.category.resolved_id),
            )
            if r.category and r.category.resolved_id
            else None
        )
        return AssistantPreview(
            operation_id=uuid.UUID(int=0),  # set by _store_operation
            intent=parsed.intent,
            status="awaiting_confirmation",
            summary=summary,
            amount_rial=r.amount_rial,
            amount_toman=(r.amount_rial // 10) if r.amount_rial else None,
            occurred_on=r.occurred_on,
            occurred_on_jalali=format_jalali(r.occurred_on, persian_digits=True)
            if r.occurred_on
            else None,
            party=party_ref,
            account=acct_ref,
            to_account=to_acct_ref,
            category=cat_ref,
            direction=r.direction or None,
            new_party_suggested=bool(
                r.party and r.party.suggest_create and not r.party.resolved_id
            ),
            expires_at=self.now() + timedelta(seconds=ASSISTANT_OPERATION_TTL_SECONDS),
            created_at=self.now(),
        )

    def _summarize(self, parsed: ParsedCommand, r: _Resolved) -> str:
        amt = format_toman(r.amount_rial) if r.amount_rial else "—"
        d = format_jalali(r.occurred_on, persian_digits=True) if r.occurred_on else "—"
        party = (
            self._name_of_party(r.party.resolved_id)
            if r.party and r.party.resolved_id
            else (parsed.party_text or "—")
        )
        acct = (
            self._name_of_account(r.account.resolved_id)
            if r.account and r.account.resolved_id
            else "—"
        )
        intent = parsed.intent
        if intent == "create_income":
            return f"ثبت درآمد {amt} تومان از «{party}» در حساب «{acct}» به تاریخ {d}"
        if intent == "create_expense":
            return f"ثبت هزینه {amt} تومان در حساب «{acct}» به تاریخ {d}"
        if intent == "create_transfer":
            to = (
                self._name_of_account(r.to_account.resolved_id)
                if r.to_account and r.to_account.resolved_id
                else "—"
            )
            return f"انتقال {amt} تومان از «{acct}» به «{to}» به تاریخ {d}"
        if intent == "create_debt":
            dir_fa = "بدهی (پرداختنی)" if r.direction == "payable" else "مطالبات (دریافتنی)"
            return f"ثبت {dir_fa} {amt} تومان برای «{party}» به تاریخ {d}"
        if intent == "settle_debt":
            return f"تسویه {amt} تومان از بدهی «{party}» از حساب «{acct}»"
        if intent == "create_cheque":
            dir_fa = "صادره" if r.direction == "issued" else "وصولی"
            return f"ثبت چک {dir_fa} {amt} تومان برای «{party}» سررسید {d}"
        if intent == "update_cheque_status":
            return "تغییر وضعیت چک"
        return parsed.raw_text

    def _name_of_party(self, pid: str | None) -> str:
        if not pid:
            return "—"
        try:
            p = self._reference.get_party(uuid.UUID(pid))
            return p.name
        except Exception:
            return "—"

    def _name_of_account(self, aid: str | None) -> str:
        if not aid:
            return "—"
        try:
            a = self._reference.get_account(uuid.UUID(aid))
            return a.name
        except Exception:
            return "—"

    def _name_of_category(self, cid: str | None) -> str:
        if not cid:
            return "—"
        # linear scan is fine (few categories per user)
        for kind in (CategoryKind.INCOME, CategoryKind.EXPENSE):
            for c in self._reference.list_categories(kind=kind):
                if str(c.id) == cid:
                    return c.name
        return "—"

    # ------------------------------------------------------------------ storage
    def _store_operation(
        self,
        raw_text: str,
        parsed: ParsedCommand,
        payload: dict[str, Any],
        preview: AssistantPreview,
        *,
        status: str,
    ) -> None:
        payload_hash = self._hash_payload(payload)
        expires_at = self.now() + timedelta(seconds=ASSISTANT_OPERATION_TTL_SECONDS)
        # Idempotency: (user_id, payload_hash) is unique by constraint. If the same
        # command was already parsed — e.g. voice input returns the same transcript
        # twice, or the user retypes an identical command — reuse the existing row
        # instead of crashing on the unique constraint.
        op = self.session.execute(
            select(AssistantOperation).where(
                AssistantOperation.user_id == self.user_id,
                AssistantOperation.payload_hash == payload_hash,
            )
        ).scalar_one_or_none()
        if op is None:
            op = AssistantOperation(
                user_id=self.user_id,
                intent=parsed.intent,
                raw_text=raw_text,
                parsed_command=_json_safe(parsed.__dict__),
                payload=payload,
                payload_hash=payload_hash,
                status=status,
                request_id=self.ctx.request_id,
                expires_at=expires_at,
            )
            self.session.add(op)
        elif op.status in ("confirmed", "executed", "failed"):
            # Terminal state: the user already finalized this exact command. Return
            # it as-is (confirm() is itself idempotent via the payload_hash-derived
            # Idempotency-Key) — do not revive a finalized operation.
            pass
        else:
            # Preview/pending state (awaiting_confirmation, needs_clarification,
            # unknown, rejected, query, expired): refresh mutable fields and renew
            # the TTL so the latest parse wins.
            op.intent = parsed.intent
            op.raw_text = raw_text
            op.parsed_command = _json_safe(parsed.__dict__)
            op.payload = payload
            op.status = status
            op.request_id = self.ctx.request_id
            op.expires_at = expires_at
        self.session.flush()
        # mutate the preview to carry the real id (dataclass is frozen → replace)
        object.__setattr__(preview, "operation_id", op.id)
        object.__setattr__(preview, "expires_at", op.expires_at)
        object.__setattr__(preview, "created_at", op.created_at)

    def _store_unknown(self, raw_text: str, parsed: ParsedCommand) -> AssistantPreview:
        preview = AssistantPreview(
            operation_id=uuid.UUID(int=0),
            intent="unknown",
            status="unknown",
            summary="متوجه نشدم. مثال: «۲۰ میلیون تومان درآمد فروش از حساب صندوق ثبت کن»",
            created_at=self.now(),
        )
        payload = {"intent": "unknown", "raw_text": raw_text}
        self._store_operation(raw_text, parsed, payload, preview, status="rejected")
        return preview

    def _store_clarification(
        self, raw_text: str, parsed: ParsedCommand, r: _Resolved
    ) -> AssistantPreview:
        assert r.clarification is not None
        preview = AssistantPreview(
            operation_id=uuid.UUID(int=0),
            intent=parsed.intent,
            status="needs_clarification",
            summary=self._summarize(parsed, r),
            clarification_question=r.clarification.question,
            clarification_options=list(r.clarification.options),
            clarification_input=r.clarification.input_type,  # v0.7.2.10: date picker hint
            amount_rial=r.amount_rial,
            amount_toman=(r.amount_rial // 10) if r.amount_rial else None,
            created_at=self.now(),
        )
        payload: dict[str, Any] = {
            "intent": parsed.intent,
            "_pending": {
                "field": r.clarification.field,
                "question": r.clarification.question,
                "options": [o.model_dump() for o in r.clarification.options],
                "input_type": r.clarification.input_type,
            },
        }
        self._store_operation(raw_text, parsed, payload, preview, status="needs_clarification")
        return preview

    def _update_clarification(
        self, op: AssistantOperation, parsed: ParsedCommand, r: _Resolved
    ) -> AssistantPreview:
        assert r.clarification is not None
        preview = AssistantPreview(
            operation_id=op.id,
            intent=parsed.intent,
            status="needs_clarification",
            summary=self._summarize(parsed, r),
            clarification_question=r.clarification.question,
            clarification_options=list(r.clarification.options),
            clarification_input=r.clarification.input_type,  # v0.7.2.10: date picker hint
            amount_rial=r.amount_rial,
            amount_toman=(r.amount_rial // 10) if r.amount_rial else None,
            expires_at=op.expires_at,
            created_at=op.created_at,
        )
        op.intent = parsed.intent
        op.parsed_command = _json_safe(parsed.__dict__)
        op.payload = {
            "intent": parsed.intent,
            "_pending": {
                "field": r.clarification.field,
                "question": r.clarification.question,
                "options": [o.model_dump() for o in r.clarification.options],
                "answers": list(r.clarification.answers),
                "input_type": r.clarification.input_type,
            },
        }
        op.status = "needs_clarification"
        self.session.flush()
        return preview

    def _update_operation(
        self,
        op: AssistantOperation,
        parsed: ParsedCommand,
        payload: dict[str, Any],
        preview: AssistantPreview,
        *,
        status: str,
    ) -> None:
        op.intent = parsed.intent
        op.parsed_command = _json_safe(parsed.__dict__)
        op.payload = payload
        op.payload_hash = self._hash_payload(payload)
        op.status = status
        object.__setattr__(preview, "operation_id", op.id)
        object.__setattr__(preview, "expires_at", op.expires_at)
        object.__setattr__(preview, "created_at", op.created_at)
        self.session.flush()

    def _preview_from_operation(self, op: AssistantOperation) -> AssistantPreview:
        result = op.result
        status = op.status
        summary = ""
        if status == "executed" and result:
            summary = "عملیات با موفقیت ثبت شد."
        elif status == "rejected":
            summary = "عملیات لغو شد."
        elif status == "expired":
            summary = "پیش‌نمایش منقضی شد."
        elif status == "failed":
            summary = op.error_message or "خطا در اجرا."
        return AssistantPreview(
            operation_id=op.id,
            intent=op.intent,
            status=status,  # type: ignore[arg-type]
            summary=summary,
            result=result,
            expires_at=op.expires_at,
            created_at=op.created_at,
        )

    def _load_operation(self, operation_id: uuid.UUID) -> AssistantOperation:
        # re-set the RLS context right before the query (belt-and-suspenders:
        # the service-layer user_id filter is the primary guard per docs/06)
        self._set_user_context()
        op = self.session.execute(
            select(AssistantOperation).where(
                AssistantOperation.id == operation_id,
                AssistantOperation.user_id == self.user_id,
            )
        ).scalar_one_or_none()
        if op is None:
            raise NotFound("عملیات دستیار پیدا نشد.", code="ASSISTANT_OPERATION_NOT_FOUND")
        return op

    def _is_expired(self, op: AssistantOperation) -> bool:
        return self.now() > op.expires_at

    def _mark_expired(self, op: AssistantOperation) -> None:
        op.status = "expired"
        self.session.flush()

    def _hash_payload(self, payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode()).hexdigest()

    # ------------------------------------------------------------------ execution
    def _execute(self, intent: str, payload: dict[str, Any], idem_key: str) -> dict[str, Any]:
        cmd_data = payload.get("command", {})
        if intent in ("create_income", "create_expense"):
            kind = TransactionKind(cmd_data["kind"])
            cmd = CreateTransaction(
                kind=kind,
                amount_rial=cmd_data["amount_rial"],
                account_id=uuid.UUID(cmd_data["account_id"]),
                category_id=uuid.UUID(cmd_data["category_id"]),
                occurred_on=__import__("datetime").date.fromisoformat(cmd_data["occurred_on"]),
                party_id=uuid.UUID(cmd_data["party_id"]) if cmd_data.get("party_id") else None,
                description=cmd_data.get("description"),
            )
            result = self._ledger.create_transaction(cmd, idempotency_key=idem_key)
            return {"transaction": _json_safe(result.transaction)}

        if intent == "create_transfer":
            cmd = CreateTransfer(
                from_account_id=uuid.UUID(cmd_data["from_account_id"]),
                to_account_id=uuid.UUID(cmd_data["to_account_id"]),
                amount_rial=cmd_data["amount_rial"],
                occurred_on=__import__("datetime").date.fromisoformat(cmd_data["occurred_on"]),
                description=cmd_data.get("description"),
            )
            result = self._ledger.create_transfer(cmd, idempotency_key=idem_key)
            return {"transaction": _json_safe(result.transaction)}

        if intent == "create_debt":
            # v0.7.2.8: same as create_cheque — when the party name was new
            # (suggest_create), the payload carries party_id=UUID(0) plus
            # new_party_name; create the party here instead of dying with a
            # raw NotFound («۵ میلیون از مریم طلب دارم» on a fresh install).
            party_id = uuid.UUID(cmd_data["party_id"])
            if party_id == uuid.UUID(int=0):
                new_name = payload.get("new_party_name") or ""
                if not new_name:
                    raise AssistantError(
                        "طرف حساب بدهی مشخص نیست.", code="ASSISTANT_DEBT_PARTY_MISSING"
                    )
                created = self._reference.create_party(
                    CreateParty(
                        name=new_name,
                        type=PartyType.COMPANY if "شرکت" in new_name else PartyType.PERSON,
                    )
                )
                party_id = created.id
            cmd = CreateDebt(
                party_id=party_id,
                direction=DebtDirection(cmd_data["direction"]),
                amount_rial=cmd_data["amount_rial"],
                issued_on=__import__("datetime").date.fromisoformat(cmd_data["issued_on"]),
                due_date=__import__("datetime").date.fromisoformat(cmd_data["due_date"])
                if cmd_data.get("due_date")
                else None,
                description=cmd_data.get("description"),
            )
            result = self._debt.create_debt(cmd, idempotency_key=idem_key)
            return {"debt": _json_safe(result.debt)}

        if intent == "settle_debt":
            party_id = cmd_data.get("party_id")
            amount = cmd_data["amount_rial"]
            account_id = uuid.UUID(cmd_data["account_id"])
            paid_on = __import__("datetime").date.fromisoformat(cmd_data["paid_on"])
            # find the first open debt for this party
            debts = self._debt.list_debts(direction=None, status=None)
            target = None
            for d in debts:
                if str(d.party_id) == str(party_id) and d.status.value in ("open", "partial"):
                    target = d
                    break
            if target is None:
                raise AssistantError("بدهی بازی برای این شخص پیدا نشد.", code="ASSISTANT_NO_DEBT")
            settle_cmd = SettleDebt(amount_rial=amount, account_id=account_id, paid_on=paid_on)
            result = self._debt.settle_debt(target.id, settle_cmd, idempotency_key=idem_key)
            return {
                "debt": _json_safe(result.debt),
                "settlement": _json_safe(result.settlement) if result.settlement else None,
            }

        if intent == "create_cheque":
            # v0.7.2.3: the user answered the party question with a name that
            # matched nobody → create the party first, then the cheque.
            party_id = uuid.UUID(cmd_data["party_id"])
            if party_id == uuid.UUID(int=0):
                new_name = payload.get("new_party_name") or ""
                if not new_name:
                    raise AssistantError(
                        "طرف حساب چک مشخص نیست.", code="ASSISTANT_CHEQUE_PARTY_MISSING"
                    )
                created = self._reference.create_party(
                    CreateParty(
                        name=new_name,
                        type=PartyType.COMPANY if "شرکت" in new_name else PartyType.PERSON,
                    )
                )
                party_id = created.id
            cmd = CreateCheque(
                direction=ChequeDirection(cmd_data["direction"]),
                party_id=party_id,
                cheque_number=cmd_data["cheque_number"],
                bank_name=cmd_data["bank_name"],
                amount_rial=cmd_data["amount_rial"],
                due_date=__import__("datetime").date.fromisoformat(cmd_data["due_date"]),
                description=cmd_data.get("description"),
            )
            result = self._cheque.create_cheque(cmd, idempotency_key=idem_key)
            return {"cheque": _json_safe(result.cheque)}

        if intent == "update_cheque_status":
            # simplified: the description carries the raw command; the user confirms
            # via the normal cheque endpoints. For now, return a note.
            return {"note": "تغییر وضعیت چک را از صفحه چک‌ها انجام دهید."}

        raise AssistantError(f"قصد پشتیبانی‌نشده: {intent}", code="ASSISTANT_UNSUPPORTED_INTENT")

    # ------------------------------------------------------------------ queries
    def _handle_query(self, raw_text: str, parsed: ParsedCommand) -> AssistantPreview:
        norm = normalize_persian(parsed.query_text)
        answer_text = ""
        sources: list[str] = []

        if "مانده" in norm or "موجودی" in norm or "موجودی کل" in norm or "چقدر پول" in norm:
            total = self._reports.total_balance()
            answer_text = f"موجودی کل شما: {format_toman(total)} تومان است."
            sources.append("/reports/dashboard")
        elif "بدهی" in norm or "مطالبات" in norm:
            payable = self._reports.upcoming(
                __import__("app.domain.enums", fromlist=["DebtDirection"]).DebtDirection.PAYABLE,
                until=self.today() + timedelta(days=365),
            )
            receivable = self._reports.upcoming(
                __import__("app.domain.enums", fromlist=["DebtDirection"]).DebtDirection.RECEIVABLE,
                until=self.today() + timedelta(days=365),
            )
            answer_text = f"بدهی‌های پرداختنی: {format_toman(sum(i.amount_rial for i in payable.items))} تومان. مطالبات: {format_toman(sum(i.amount_rial for i in receivable.items))} تومان."
            sources.append("/reports/upcoming")
        else:
            dash = self._reports.dashboard()
            answer_text = f"موجودی کل: {format_toman(dash.total_balance_rial)} تومان. درآمد ماه: {format_toman(dash.month_income_rial)} تومان. هزینه ماه: {format_toman(dash.month_expense_rial)} تومان."
            sources.append("/reports/dashboard")

        preview = AssistantPreview(
            operation_id=uuid.UUID(int=0),
            intent="query",
            status="query",
            summary=answer_text,
            query_answer=answer_text,
            query_sources=sources,
            created_at=self.now(),
        )
        payload = {"intent": "query", "raw_text": raw_text, "answer": answer_text}
        self._store_operation(raw_text, parsed, payload, preview, status="executed")
        return preview


def _json_safe(obj: Any) -> Any:
    """Recursively convert pydantic models / dataclasses / dates to JSON-safe dicts."""
    if obj is None:
        return None
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if hasattr(obj, "__dict__"):
        return {k: _json_safe(v) for k, v in obj.__dict__.items() if not k.startswith("_")}
    return str(obj)
