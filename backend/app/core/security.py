"""Password hashing, access tokens (JWT) and opaque refresh tokens.

* Passwords: Argon2id (parameters are embedded in each hash, so they can be raised later).
* Access token: short-lived HS256 JWT, kept in browser memory only.
* Refresh token: 48 random bytes; only its SHA-256 digest is stored.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

ALGORITHM = "HS256"
ISSUER = "sfa"
TOKEN_TYPE = "access"  # noqa: S105 - a type label, not a secret


class TokenExpiredError(Exception):
    pass


class InvalidTokenError(Exception):
    pass


def make_hasher(settings: Settings) -> PasswordHasher:
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_kib,
        parallelism=settings.argon2_parallelism,
    )


def hash_password(hasher: PasswordHasher, password: str) -> str:
    return hasher.hash(password)


def verify_password(hasher: PasswordHasher, password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


@lru_cache
def _dummy_password() -> str:
    return secrets.token_urlsafe(24)


def dummy_hash(hasher: PasswordHasher) -> str:
    """A valid hash of a random password: verifying against it burns the same CPU as a real
    check, so login time does not reveal whether an e-mail address is registered."""
    return hasher.hash(_dummy_password())


@dataclass(frozen=True)
class AccessToken:
    token: str
    expires_in: int  # seconds


def create_access_token(settings: Settings, *, user_id: uuid.UUID, now: datetime) -> AccessToken:
    lifetime = timedelta(minutes=settings.access_token_minutes)
    payload = {
        "iss": ISSUER,
        "typ": TOKEN_TYPE,
        "sub": str(user_id),
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm=ALGORITHM)
    return AccessToken(token=token, expires_in=int(lifetime.total_seconds()))


def decode_access_token(settings: Settings, token: str, *, now: datetime) -> uuid.UUID:
    """Return the user id of a valid access token. `now` is injected so tests control time."""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[ALGORITHM],  # never trust the header's `alg` (blocks "none")
            issuer=ISSUER,
            options={
                "require": ["exp", "iat", "sub", "jti", "iss"],
                "verify_exp": False,  # checked below against the injected clock
                "verify_iat": False,
            },
        )
        if payload.get("typ") != TOKEN_TYPE:
            raise InvalidTokenError
        if int(payload["exp"]) <= int(now.timestamp()):
            raise TokenExpiredError
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise InvalidTokenError from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
