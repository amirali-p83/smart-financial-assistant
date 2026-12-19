"""Registration, login, token rotation and per-user settings.

Refresh tokens are opaque and stored only as SHA-256 digests. Each login starts a *family*;
every refresh replaces the token by a new one in the same family. Presenting a token that was
already replaced means it was copied, so the whole family is revoked (docs/adr/0006).
Two browser tabs can legitimately refresh at the same moment, so a replaced token presented
within `REFRESH_GRACE` seconds only gets an error ("retry"), without revoking anything.
"""

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    InvalidTokenError,
    TokenExpiredError,
    create_access_token,
    decode_access_token,
    dummy_hash,
    hash_password,
    hash_token,
    make_hasher,
    new_refresh_token,
    verify_password,
)
from app.domain.enums import Source
from app.domain.errors import Conflict, RuleViolation, Unauthenticated
from app.models import AuditLog, RefreshToken, User, UserSettings
from app.services.reference import clean_name, seed_default_categories

logger = logging.getLogger("app.auth")

REFRESH_GRACE = timedelta(seconds=10)
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128
DISPLAY_UNITS = ("toman", "rial")
MAX_REMINDER_OFFSET_DAYS = 365
MAX_REMINDER_OFFSETS = 5

_BAD_CREDENTIALS = ("INVALID_CREDENTIALS", "ایمیل یا رمز عبور اشتباه است.")

Clock = Callable[[], datetime]


@dataclass(frozen=True)
class IssuedTokens:
    user_id: uuid.UUID
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


def normalize_email(email: str) -> str:
    return email.strip().lower()


def check_password_policy(password: str, email: str) -> None:
    """Length 10–128, no trivial repetition, and nothing derived from the e-mail address."""
    issue: str | None = None
    local = email.split("@", 1)[0].lower()
    if len(password) < MIN_PASSWORD_LENGTH:
        issue = "too_short"
    elif len(password) > MAX_PASSWORD_LENGTH:
        issue = "too_long"
    elif len(set(password)) < 4 or re.fullmatch(r"\d+", password):
        issue = "too_simple"
    elif len(local) >= 4 and local in password.lower():
        issue = "contains_email"
    if issue is not None:
        raise RuleViolation(
            "رمز عبور باید حداقل ۱۰ نویسه باشد، ساده یا شبیه ایمیل نباشد.",
            code="WEAK_PASSWORD",
            details=[{"field": "password", "issue": issue}],
        )


class AuthService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        clock: Clock | None = None,
        hasher: PasswordHasher | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.clock: Clock = clock or (lambda: datetime.now(UTC))
        self.hasher = hasher or make_hasher(settings)

    # --------------------------------------------------------------- helpers
    def _set(self, name: str, value: str) -> None:
        self.session.execute(text("SELECT set_config(:n, :v, true)"), {"n": name, "v": value})

    def _as_user(self, user_id: uuid.UUID) -> None:
        self._set("app.user_id", str(user_id))

    def _audit(self, user_id: uuid.UUID, action: str, entity_id: uuid.UUID | None = None) -> None:
        self.session.add(
            AuditLog(
                user_id=user_id,
                action=action,
                entity_type="user",
                entity_id=entity_id or user_id,
                source=Source.UI,
            )
        )

    def _issue(
        self, user_id: uuid.UUID, family_id: uuid.UUID, user_agent: str | None
    ) -> tuple[IssuedTokens, RefreshToken]:
        now = self.clock()
        refresh = new_refresh_token()
        row = RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_token(refresh),
            expires_at=now + timedelta(days=self.settings.refresh_token_days),
            user_agent=(user_agent or "")[:300] or None,
        )
        self.session.add(row)
        self.session.flush()
        access = create_access_token(self.settings, user_id=user_id, now=now)
        issued = IssuedTokens(
            user_id=user_id,
            access_token=access.token,
            expires_in=access.expires_in,
            refresh_token=refresh,
            refresh_expires_at=row.expires_at,
        )
        return issued, row

    def _revoke_family(self, user_id: uuid.UUID, family_id: uuid.UUID) -> None:
        self._as_user(user_id)
        self.session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.family_id == family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=self.clock())
        )

    # -------------------------------------------------------------- register
    def register(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
        business_name: str | None = None,
    ) -> User:
        email = normalize_email(email)
        check_password_policy(password, email)
        name = clean_name(full_name, "full_name") if full_name else None
        business = clean_name(business_name, "business_name") if business_name else None
        try:
            if self.session.execute(select(User.id).where(User.email == email)).first():
                raise Conflict("این ایمیل قبلاً ثبت‌نام کرده است.", code="EMAIL_ALREADY_REGISTERED")
            user = User(
                email=email,
                password_hash=hash_password(self.hasher, password),
                full_name=name,
                business_name=business,
            )
            self.session.add(user)
            self.session.flush()
            self._as_user(user.id)  # tenant tables are row-level protected
            self.session.add(UserSettings(user_id=user.id))
            seed_default_categories(self.session, user.id)
            self._audit(user.id, "user.register")
            self.session.commit()
        except IntegrityError as exc:  # two simultaneous registrations of one address
            self.session.rollback()
            raise Conflict(
                "این ایمیل قبلاً ثبت‌نام کرده است.", code="EMAIL_ALREADY_REGISTERED"
            ) from exc
        except Exception:
            self.session.rollback()
            raise
        return user

    # ----------------------------------------------------------------- login
    def login(self, *, email: str, password: str, user_agent: str | None = None) -> IssuedTokens:
        email = normalize_email(email)
        user = self.session.execute(select(User).where(User.email == email)).scalar_one_or_none()
        # Always spend one Argon2 verification, whether or not the user exists.
        stored = user.password_hash if user is not None else dummy_hash(self.hasher)
        valid = verify_password(self.hasher, stored, password)
        if user is None or not valid or not user.is_active:
            self.session.rollback()
            raise Unauthenticated(_BAD_CREDENTIALS[1], code=_BAD_CREDENTIALS[0])
        if self.hasher.check_needs_rehash(user.password_hash):
            user.password_hash = hash_password(self.hasher, password)
        self._as_user(user.id)
        issued, _ = self._issue(user.id, uuid.uuid4(), user_agent)
        self._audit(user.id, "user.login")
        self.session.commit()
        return issued

    # --------------------------------------------------------------- refresh
    def refresh(self, token: str, *, user_agent: str | None = None) -> IssuedTokens:
        digest = hash_token(token)
        self._set("app.token_hash", digest)
        row = self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == digest).with_for_update()
        ).scalar_one_or_none()
        if row is None or row.revoked_at is not None:
            self.session.rollback()
            raise Unauthenticated(
                "نشست نامعتبر است. دوباره وارد شوید.", code="INVALID_REFRESH_TOKEN"
            )
        self._as_user(row.user_id)
        now = self.clock()

        if row.rotated_at is not None:
            if now - row.rotated_at <= REFRESH_GRACE:
                # Probably another tab refreshed a moment ago: ask the client to retry.
                self.session.rollback()
                raise Unauthenticated(
                    "نشست همین حالا تمدید شد؛ دوباره تلاش کنید.", code="REFRESH_RACE"
                )
            self._revoke_family(row.user_id, row.family_id)
            self._audit(row.user_id, "user.refresh_reuse_detected")
            self.session.commit()
            logger.warning("refresh_reuse_detected", extra={"family_id": str(row.family_id)})
            raise Unauthenticated(
                "نشست نامعتبر شد. برای امنیت دوباره وارد شوید.", code="TOKEN_REUSE_DETECTED"
            )
        if row.expires_at <= now:
            self.session.rollback()
            raise Unauthenticated("نشست منقضی شده است. دوباره وارد شوید.", code="TOKEN_EXPIRED")

        user = self.session.get(User, row.user_id)
        if user is None or not user.is_active:
            self._revoke_family(row.user_id, row.family_id)
            self.session.commit()
            raise Unauthenticated(
                "نشست نامعتبر است. دوباره وارد شوید.", code="INVALID_REFRESH_TOKEN"
            )

        issued, new_row = self._issue(row.user_id, row.family_id, user_agent)
        row.rotated_at = now
        row.replaced_by = new_row.id
        self.session.commit()
        return issued

    # ---------------------------------------------------------------- logout
    def logout(self, token: str | None) -> None:
        """Revoke the whole session family of `token`. Always succeeds (idempotent)."""
        if not token:
            return
        digest = hash_token(token)
        self._set("app.token_hash", digest)
        row = self.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == digest)
        ).scalar_one_or_none()
        if row is not None:
            self._revoke_family(row.user_id, row.family_id)
            self._audit(row.user_id, "user.logout")
        self.session.commit()

    # ----------------------------------------------------------- access token
    def authenticate(self, access_token: str) -> User:
        """Validate an access token and return its (active) user."""
        try:
            user_id = decode_access_token(self.settings, access_token, now=self.clock())
        except TokenExpiredError as exc:
            raise Unauthenticated("نشست منقضی شده است.", code="TOKEN_EXPIRED") from exc
        except InvalidTokenError as exc:
            raise Unauthenticated() from exc
        user = self.session.get(User, user_id)
        self.session.rollback()  # read-only: release the snapshot
        if user is None or not user.is_active:
            raise Unauthenticated()
        return user

    # --------------------------------------------------------------- settings
    def get_settings(self, user_id: uuid.UUID) -> UserSettings:
        self._as_user(user_id)
        found = self.session.get(UserSettings, user_id)
        if found is None:  # users created before settings existed
            found = UserSettings(user_id=user_id)
            self.session.add(found)
            self.session.flush()
        self.session.commit()
        return found

    def update_settings(
        self,
        user_id: uuid.UUID,
        *,
        display_unit: str | None = None,
        reminder_offsets: list[int] | None = None,
    ) -> UserSettings:
        if display_unit is not None and display_unit not in DISPLAY_UNITS:
            raise RuleViolation(code="VALIDATION_ERROR", details=[{"field": "display_unit"}])
        offsets: list[int] | None = None
        if reminder_offsets is not None:
            offsets = sorted(set(reminder_offsets), reverse=True)
            if len(offsets) > MAX_REMINDER_OFFSETS or any(
                not 0 <= d <= MAX_REMINDER_OFFSET_DAYS for d in offsets
            ):
                raise RuleViolation(
                    "فاصله یادآوری باید حداکثر ۵ مقدار بین ۰ تا ۳۶۵ روز باشد.",
                    code="VALIDATION_ERROR",
                    details=[{"field": "reminder_offsets", "issue": "out_of_range"}],
                )
        self._as_user(user_id)
        current = self.session.get(UserSettings, user_id)
        if current is None:
            current = UserSettings(user_id=user_id)
            self.session.add(current)
        if display_unit is not None:
            current.display_unit = display_unit
        if offsets is not None:
            current.reminder_offsets = offsets
        current.updated_at = self.clock()
        self._audit(user_id, "user.settings.update")
        self.session.commit()
        return current
