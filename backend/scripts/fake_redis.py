"""Dev-only Redis substitute (docs/adr/0008-celery-redis.md).

When Docker is unavailable, run this instead of `redis-server` so the API has a
Redis-compatible endpoint for rate limiting and the readiness check. It speaks
RESP over TCP via fakeredis' TcpFakeServer, so redis-py and the readiness PING
work unchanged (the rate-limiter's Lua EVAL does not — see run_e2e.sh).

    python backend/scripts/fake_redis.py            # binds 127.0.0.1:6379

Not for production; use a real Redis (docker-compose / deploy/) there.
"""

from __future__ import annotations

import fakeredis

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6379


def main() -> None:
    # No custom signal handler: serve_forever blocks the main thread, and calling
    # server.shutdown() from a signal handler running in that same thread
    # deadlocks (socketserver.shutdown must come from another thread). The
    # default SIGTERM/SIGINT action terminates the process, which is exactly what
    # the orchestrator wants on teardown.
    server = fakeredis.TcpFakeServer((DEFAULT_HOST, DEFAULT_PORT))
    print(f"fakeredis TCP server on {DEFAULT_HOST}:{DEFAULT_PORT} (Ctrl-C to stop)")
    server.serve_forever(poll_interval=0.2)


if __name__ == "__main__":
    main()
