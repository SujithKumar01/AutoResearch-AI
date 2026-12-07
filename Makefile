# AutoResearch AI developer commands. Run `make help`.
SHELL := /bin/bash
COMPOSE := docker compose -f infra/compose/compose.yaml --env-file .env
ALEMBIC := uv run alembic -c packages/core/alembic.ini

.PHONY: help env sync infra-up infra-down infra-logs bootstrap migrate api worker web dev \
        stack-up stack-down test test-integration test-all lint typecheck web-check check prototype

help:  ## Show commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

env:  ## Create .env with random secrets (once)
	python3 scripts/init_env.py

sync:  ## Install/refresh the Python workspace (uv.lock)
	uv sync

infra-up:  ## Start postgres, redis, seaweedfs (S3), mlflow
	$(COMPOSE) --profile infra up -d --build --wait

infra-down:  ## Stop infrastructure (data volumes are kept)
	$(COMPOSE) --profile infra --profile app down

infra-logs:
	$(COMPOSE) --profile infra logs -f --tail 100

migrate:  ## Apply database migrations (owner role)
	$(ALEMBIC) upgrade head

bootstrap: migrate  ## Migrations + create buckets
	uv run python -m autoresearch_core.bootstrap

api:  ## Run the API natively with reload (http://localhost:8100)
	uv run uvicorn autoresearch_api.main:create_app --factory --reload --port 8100 --no-access-log

worker:  ## Run one worker for all queues natively (dev)
	PYTHONPATH=. uv run celery -A autoresearch_worker.celery_app worker -B -Q ml,agent,default --concurrency 2 -n dev@%h

web:  ## Run the web app natively (http://localhost:3100)
	cd apps/web && npm run dev

stack-up:  ## Everything in containers (staging-like)
	$(COMPOSE) --profile infra --profile app up -d --build --wait

stack-down:
	$(COMPOSE) --profile infra --profile app down

test:  ## Unit tests (no services needed) + prototype tests
	uv run pytest -q

test-integration:  ## Integration tests (needs `make infra-up bootstrap`)
	PYTHONPATH=. uv run pytest -q -m integration

lint:  ## Ruff lint + format check
	uv run ruff check packages apps/api apps/worker tests/integration conftest.py scripts/init_env.py scripts/export_openapi.py
	uv run ruff format --check packages apps/api apps/worker

typecheck:  ## MyPy (strict) on platform packages
	uv run mypy

web-check:  ## Web: lint, type check, build
	cd apps/web && npm run lint && npm run typecheck && npm run build

check: lint typecheck test web-check  ## Everything CI runs, except integration tests

prototype:  ## Run the original Streamlit prototype
	uv run streamlit run app.py --server.port 8502
