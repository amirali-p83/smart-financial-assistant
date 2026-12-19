"""Fixed-window rate limiting on Redis (docs/05-api-contract.md §5.1, threat T-06/T-15).

Identifiers (e-mail addresses, IPs, user ids) are hashed before they become Redis keys.
"""

import hashlib
import logging
from dataclasses import dataclass

import redis
from fastapi import Request

from app.core.errors import RateLimitedError, ServiceUnavailableError

logger = logging.getLogger("app.rate_limit")

# Atomic "increment and set the expiry on first hit"; returns {count, ttl}.
_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {count, redis.call('TTL', KEYS[1])}
"""


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    window_seconds: int


LOGIN_PER_IP_EMAIL = Rule("login_ip_email", 5, 60)
LOGIN_PER_EMAIL = Rule("login_email", 20, 3600)
REGISTER_PER_IP = Rule("register_ip", 5, 3600)
REFRESH_PER_IP = Rule("refresh_ip", 60, 60)
WRITES_PER_USER = Rule("writes_user", 120, 60)


class RateLimiter:
    def __init__(self, client: redis.Redis, *, enabled: bool = True) -> None:
        self._client = client
        self._enabled = enabled
        self._script = client.register_script(_SCRIPT)

    def check(self, rule: Rule, identifier: str, *, fail_closed: bool = False) -> None:
        """Count one hit; raise 429 when over the limit.

        If Redis is unreachable: `fail_closed` (login/register) answers 503, otherwise the
        request is allowed and the problem is logged.
        """
        if not self._enabled:
            return
        digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:32]
        try:
            count, ttl = self._script(keys=[f"rl:{rule.name}:{digest}"], args=[rule.window_seconds])
        except redis.RedisError as exc:
            logger.warning(
                "rate_limiter_unavailable",
                extra={"rule": rule.name, "error_type": type(exc).__name__},
            )
            if fail_closed:
                raise ServiceUnavailableError() from exc
            return
        if int(count) > rule.limit:
            retry_after = max(int(ttl), 1)
            raise RateLimitedError(headers={"Retry-After": str(retry_after)})


def client_ip(request: Request, trusted_proxy_count: int) -> str:
    """Client address. X-Forwarded-For is only honoured when proxies are configured, and only
    the entry added by the outermost trusted proxy is used (earlier entries are spoofable)."""
    if trusted_proxy_count > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= trusted_proxy_count:
            return parts[-trusted_proxy_count]
    return request.client.host if request.client else "unknown"
