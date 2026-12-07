# tests

Cross-service tests. Unit tests live next to each package (`packages/*/tests`, `apps/*/tests`).

- `tests/integration/` — API + PostgreSQL, worker + Redis, storage, MLflow (Docker services)
- `tests/e2e/` — Playwright user journeys
- `tests/security/` — authz, cross-tenant access, upload abuse
- `tests/ml_reliability/` — corrupted datasets, leakage, reproducibility, metric correctness

The prototype's current tests remain in `tests/test_pipeline.py` until Phase 3 moves them to `packages/engine/tests`.
