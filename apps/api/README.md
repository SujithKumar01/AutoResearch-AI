# apps/api — FastAPI service

Stateless HTTP API: routers -> services (authorization lives here) -> repositories (tenant-filtered) -> PostgreSQL.
Never trains models; long work is enqueued to Celery. Exposes `/healthz`, `/readyz`, `/metrics`, `/api/v1/...`.

Built from Phase 1. Contracts: `docs/API_DOCUMENTATION.md`.
