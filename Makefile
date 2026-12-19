# Convenience wrappers. Every target is a plain command you can also run by hand (see README).
.PHONY: up down migrate api web worker test lint fmt openapi e2e seed

up:        ## start PostgreSQL + Redis
	docker compose up -d --wait

down:
	docker compose down

migrate:   ## apply database migrations
	cd backend && uv run alembic upgrade head

api:       ## run the API with auto-reload on :8000
	cd backend && uv run uvicorn app.main:create_app --factory --reload --port 8000 --no-access-log

worker:    ## background reminder jobs: worker + beat in one process (phase 6)
	cd backend && uv run celery -A app.jobs.worker worker --beat -l INFO --pool=solo

web:       ## run the frontend dev server on :5173
	pnpm --dir frontend dev

test:
	cd backend && uv run pytest
	pnpm --dir frontend test

lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy
	pnpm --dir frontend lint && pnpm --dir frontend typecheck

fmt:
	cd backend && uv run ruff check --fix . && uv run ruff format .
	pnpm --dir frontend format

openapi:   ## regenerate backend/openapi.json and the frontend TypeScript types
	cd backend && uv run python -m app.openapi
	pnpm --dir frontend gen:api

seed:      ## seed the demo tenant (requires `make api` running on :8000)
	cd backend && uv run python scripts/seed_demo.py

e2e:       ## boot stack + seed + run the Playwright "ثبت چک ← داشبورد" scenario (390/820/1440)
	bash scripts/run_e2e.sh
