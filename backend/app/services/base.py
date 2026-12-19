"""Shared machinery of the financial services.

Unit of work: every public service method is exactly one database transaction. It
  1. sets the Row Level Security context (`app.user_id`),
  2. optionally claims an idempotency key (inside the same transaction),
  3. runs the operation, writes audit rows,
  4. commits (deferred ledger-consistency triggers run here) or rolls everything back.
Because the idempotency row is committed together with the effects, a retried request can
never observe "key stored, effects missing" or the opposite.
"""

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.enums import CategoryKind, Source
from app.domain.errors import Conflict, DomainError, NotFound, RuleViolation
from app.domain.jalali import tehran_today
from app.models import Account, AuditLog, Category, IdempotencyKey, Party

logger = logging.getLogger("app.services")

Clock = Callable[[], datetime]
IDEMPOTENCY_TTL = timedelta(hours=24)
IDEMPOTENCY_KEY_PATTERN = re.compile(r"[A-Za-z0-9._:-]{8,128}")  # a UUID fits; matches the DB CHECK

_UNIQUE_VIOLATIONS: dict[str, tuple[str, str]] = {
    "uq_accounts_user_id_name": ("DUPLICATE_NAME", "حسابی با این نام قبلاً ثبت شده است."),
    "uq_categories_user_id_kind_name": ("DUPLICATE_NAME", "دسته‌ای با این نام قبلاً ثبت شده است."),
    "uq_parties_user_id_name": ("DUPLICATE_NAME", "شخصی با این نام قبلاً ثبت شده است."),
    "uq_cheques_user_id_direction_bank_name_cheque_number": (
        "DUPLICATE_CHEQUE",
        "چکی با همین شماره و بانک قبلاً ثبت شده است.",
    ),
    "uq_transactions_reverses_transaction_id": ("ALREADY_VOIDED", "این عملیات قبلاً ابطال شده است."),
}


@dataclass(frozen=True)
class Context:
    """Who is acting, and the services' only source of 'now' (injectable for tests)."""

    user_id: uuid.UUID
    source: Source = Source.UI
    request_id: str | None = None
    clock: Clock = field(default=lambda: datetime.now(UTC))


def request_hash(command: BaseModel | None) -> str:
    payload = command.model_dump(mode="json") if command is not None else {}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def snapshot(obj: Any, *fields: str) -> dict[str, Any]:
    """JSON-safe copy of selected attributes (for the audit log)."""
    raw = {name: getattr(obj, name) for name in fields}
    return dict(json.loads(json.dumps(raw, default=str, ensure_ascii=False)))


def map_integrity_error(exc: IntegrityError) -> Exception:
    """Translate a known unique-violation (a race the pre-checks missed) into a domain error."""
    diag = getattr(exc.orig, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if name in _UNIQUE_VIOLATIONS:
        code, message = _UNIQUE_VIOLATIONS[name]
        return Conflict(message, code=code)
    return exc


class ServiceBase:
    def __init__(self, session: Session, ctx: Context) -> None:
        self.session = session
        self.ctx = ctx
        self.user_id = ctx.user_id

    # ------------------------------------------------------------------ time
    def now(self) -> datetime:
        return self.ctx.clock()

    def today(self) -> date:
        return tehran_today(self.now())

    def require_not_future(self, value: date, field_name: str) -> None:
        if value > self.today():
            raise RuleViolation(
                "تاریخ نمی‌تواند در آینده باشد؛ برای رویداد آینده از چک یا بدهی استفاده کنید.",
                code="FUTURE_DATE_NOT_ALLOWED",
                details=[{"field": field_name, "issue": "future_date"}],
            )

    # ------------------------------------------------------------ transactions
    def _set_user_context(self) -> None:
        self.session.execute(
            text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(self.user_id)}
        )

    @contextmanager
    def read(self) -> Iterator[None]:
        """A read-only transaction scoped to the current user."""
        try:
            self._set_user_context()
            yield
        finally:
            self.session.rollback()

    def execute[R: BaseModel](
        self,
        endpoint: str,
        command: BaseModel | None,
        key: str | None,
        result_type: type[R],
        operation: Callable[[], R],
    ) -> R:
        if key is not None and not IDEMPOTENCY_KEY_PATTERN.fullmatch(key):
            raise RuleViolation(
                "کلید ایدمپوتنسی باید ۸ تا ۱۲۸ نویسه (حروف لاتین، عدد و . _ : -) باشد.",
                code="VALIDATION_ERROR",
                details=[{"field": "Idempotency-Key", "issue": "invalid_format"}],
            )
        try:
            self._set_user_context()
            if key is not None:
                replay = self._claim_key(endpoint, key, command)
                if replay is not None:
                    self.session.rollback()
                    return result_type.model_validate(replay)
            result = operation()
            if key is not None:
                self._store_key_result(endpoint, key, result)
            self.session.commit()
            return result
        except IntegrityError as exc:
            self.session.rollback()
            mapped = map_integrity_error(exc)
            if mapped is exc:
                raise
            raise mapped from exc
        except BaseException:
            self.session.rollback()
            raise

    # ------------------------------------------------------------- idempotency
    def _claim_key(self, endpoint: str, key: str, command: BaseModel | None) -> Any | None:
        digest = request_hash(command)
        for _ in range(2):
            claimed = self.session.execute(
                pg_insert(IdempotencyKey)
                .values(
                    user_id=self.user_id,
                    key=key,
                    endpoint=endpoint,
                    request_hash=digest,
                    response_status=0,
                    response_body={},
                    expires_at=self.now() + IDEMPOTENCY_TTL,
                )
                .on_conflict_do_nothing(constraint="uq_idempotency_keys_user_id_endpoint_key")
                .returning(IdempotencyKey.id)
            ).scalar_one_or_none()
            if claimed is not None:
                return None  # we own the key; run the operation
            existing = self.session.execute(
                select(IdempotencyKey).where(
                    IdempotencyKey.user_id == self.user_id,
                    IdempotencyKey.endpoint == endpoint,
                    IdempotencyKey.key == key,
                )
            ).scalar_one()
            if existing.expires_at <= self.now():
                self.session.execute(delete(IdempotencyKey).where(IdempotencyKey.id == existing.id))
                continue  # expired: forget it and claim again
            if existing.request_hash != digest:
                raise Conflict(
                    "این کلید ایدمپوتنسی قبلاً با درخواست دیگری استفاده شده است.",
                    code="IDEMPOTENCY_KEY_REUSED",
                )
            return existing.response_body
        raise DomainError("claim failed")  # pragma: no cover

    def _store_key_result(self, endpoint: str, key: str, result: BaseModel) -> None:
        self.session.execute(
            update(IdempotencyKey)
            .where(
                IdempotencyKey.user_id == self.user_id,
                IdempotencyKey.endpoint == endpoint,
                IdempotencyKey.key == key,
            )
            .values(response_status=200, response_body=result.model_dump(mode="json"))
        )

    # ------------------------------------------------------------------- audit
    def audit(
        self,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID | None,
        *,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> None:
        self.session.add(
            AuditLog(
                user_id=self.user_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                before=before,
                after=after,
                request_id=self.ctx.request_id,
                source=self.ctx.source,
            )
        )

    # ------------------------------------------------------------------ lookup
    def get_owned(self, model: Any, object_id: uuid.UUID, *, lock: bool = False) -> Any:
        """Fetch a row that belongs to the current user, else NotFound (same answer for others')."""
        statement = select(model).where(model.user_id == self.user_id, model.id == object_id)
        if lock:
            statement = statement.with_for_update()
        found = self.session.execute(statement).scalar_one_or_none()
        if found is None:
            raise NotFound()
        return found

    # ------------------------------------------------------ reference-data checks
    def usable_account(self, account_id: uuid.UUID) -> Account:
        account: Account = self.get_owned(Account, account_id)
        if account.is_archived:
            raise RuleViolation(
                "حساب بایگانی‌شده برای ثبت عملیات قابل استفاده نیست.", code="ACCOUNT_ARCHIVED"
            )
        return account

    def usable_party(self, party_id: uuid.UUID | None) -> Party | None:
        if party_id is None:
            return None
        party: Party = self.get_owned(Party, party_id)
        return party

    def category_of_kind(self, category_id: uuid.UUID, kind: CategoryKind) -> Category:
        category: Category = self.get_owned(Category, category_id)
        if category.kind != kind:
            raise RuleViolation(
                "نوع دسته (درآمد/هزینه) با این عملیات سازگار نیست.", code="CATEGORY_KIND_MISMATCH"
            )
        return category
