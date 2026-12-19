#!/usr/bin/env bash
# Boot the full stack for the phase-4 Playwright E2E, seed the demo tenant, run
# the "ثبت چک ← داشبورد" scenario across the 390/820/1440 viewports, and tear
# everything down. Safe to re-run.
#
#   bash scripts/run_e2e.sh
#
# Requires: PostgreSQL on :5432 (make up), the backend venv (uv), pnpm, and the
# Playwright browsers (pnpm --dir frontend exec playwright install). When Docker
# is unavailable, backend/scripts/fake_redis.py substitutes for Redis.

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PIDS=()
cleanup() {
  echo "→ tearing down"
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
  done
  # Orphaned children of the preview server (vite spawns and detaches) would hold
  # :5173 and break the next run with "Port 5173 is already in use".
  pkill -P "${PIDS[@]:-}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Refuse to fight a stale server from an aborted earlier run.
for port in 8000 5173; do
  if ss -ltn "sport = :$port" 2>/dev/null | grep -q LISTEN; then
    echo "port $port is already in use — killing the stale holder"
    fuser -k "$port/tcp" 2>/dev/null || pkill -f "port $port" 2>/dev/null || true
    sleep 1
  fi
done

export DATABASE_URL="postgresql+psycopg://sfa:sfa_dev_password@localhost:5432/sfa"
export REDIS_URL="redis://localhost:6379/0"
export CORS_ORIGINS="http://localhost:5173"
# fakeredis speaks RESP but cannot EVAL the rate-limiter's Lua script (no lupa),
# so disable rate limiting for the E2E. Readiness still pings redis (PING works),
# and the scenario exercises the real financial write paths — just unthrottled.
export RATE_LIMIT_ENABLED="false"

# 1. Redis. Use an already-running one (e.g. the CI service, or `docker compose up`)
#    when :6379 answers; otherwise fall back to the fakeredis substitute.
if (exec 3<>/dev/tcp/127.0.0.1/6379) 2>/dev/null && echo -e "PING\r" >&3 && head -c 5 <&3 | grep -q PONG; then
  echo "→ redis already reachable on :6379"
else
  echo "→ starting fakeredis on :6379"
  backend/.venv/bin/python backend/scripts/fake_redis.py &
  PIDS+=("$!")
fi

# 2. API.
echo "→ starting API on :8000"
(cd backend && uv run uvicorn app.main:create_app --factory --port 8000 --no-access-log) &
PIDS+=("$!")

# 3. Wait for readiness.
echo "→ waiting for API readiness"
for _ in $(seq 1 40); do
  if curl -fsS http://localhost:8000/api/v1/health/ready >/dev/null 2>&1; then
    echo "  API ready"; break
  fi
  sleep 0.5
done
curl -fsS http://localhost:8000/api/v1/health/ready >/dev/null || { echo "API never became ready"; exit 1; }

# 4. Seed the demo tenant.
echo "→ seeding demo tenant"
backend/.venv/bin/python backend/scripts/seed_demo.py

# 5. Frontend preview (build first, then serve the production bundle).
echo "→ building + serving frontend on :5173"
pnpm --dir frontend build >/dev/null
# Run vite directly (not via pnpm) so teardown's SIGTERM doesn't make pnpm print
# a cosmetic "ELIFECYCLE Command failed" for the killed child process.
(cd frontend && node node_modules/vite/bin/vite.js preview --port 5173 --strictPort) &
PIDS+=("$!")
for _ in $(seq 1 40); do
  if curl -fsS http://localhost:5173/ >/dev/null 2>&1; then
    echo "  frontend ready"; break
  fi
  sleep 0.5
done

# 6. Playwright.
echo "→ running Playwright"
pnpm --dir frontend exec playwright test "$@"
