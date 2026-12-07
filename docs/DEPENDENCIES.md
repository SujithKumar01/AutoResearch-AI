# Dependencies and compatibility

Checked on **7 November 2026** on the development machine. Python versions were resolved together with
`uv pip compile --python-version 3.12`, with no conflicts. Frontend versions were resolved together with
`npm install --dry-run`, with no peer conflicts after the pins below. Docker images were checked for an `arm64`
manifest with `docker manifest inspect`.

Exact pins are in `uv.lock` and `apps/web/package-lock.json` (Phase 1). Both are to be committed with the first commit. Renovate or Dependabot
proposes updates, and CI must pass before any update is merged.

## 1. Development machine

| Item | Found | Requirement |
|---|---|---|
| Hardware | MacBook Air, Apple **M4**, 10 cores (4 performance + 6 efficiency), **16 GB** RAM, 112 GB free disk | ≥ 16 GB RAM, ≥ 30 GB free |
| OS | macOS 26.3.1 (arm64) | macOS 14+ |
| Docker | Docker 29.7.2, Compose v5.4.0, VM 10 CPU / **8 GB** | VM ≥ 8 GB for the full stack (`--profile app --profile obs`) |
| Python | system 3.14.5; project venv **3.12.12** via uv 0.10.2 | 3.12 (ADR-002) |
| Node.js | **24.13.0**, npm 11.18.0 | ≥ 20.9 (Next.js 16); 24 LTS recommended |
| pnpm | not installed | not needed: npm is used (ADR-019) |
| git | 2.50.1; repository initialised, **no commits yet** | commit the prototype before restructuring |
| Homebrew | 7.0.11 | `brew install libomp` (XGBoost/LightGBM, already working) |
| Not needed on the host | psql, redis-server, gh | run in containers; `gh` optional for CI work |

## 2. Backend (Python 3.12)

| Package | Version resolved | Purpose |
|---|---|---|
| fastapi | 0.162.1 | HTTP API |
| uvicorn[standard] | 0.54.0 | ASGI server |
| pydantic | 2.14.3 | schemas and validation |
| pydantic-settings | 2.16.2 | configuration |
| sqlalchemy[asyncio] | 2.1.8 | ORM |
| asyncpg | 0.32.0 | async driver for the API |
| psycopg[binary] | 3.3.8 | sync driver (workers, Alembic, LangGraph checkpointer) |
| alembic | 1.20.1 | migrations |
| celery[redis] | 5.7.0 | background jobs |
| redis | 8.1.0 | client |
| boto3 | 1.43.x | S3 API |
| argon2-cffi | 25.1.0 | Argon2id password hashing |
| pyjwt | 2.15.1 | access tokens |
| slowapi | 0.1.10 | rate limiting (Redis storage) |
| structlog | 26.1.0 | JSON logs |
| python-multipart | latest | uploads |
| httpx | 0.28.1 | test client, LLM adapters |
| langgraph | 1.2.20 | agent graph |
| langgraph-checkpoint-postgres | 3.2.0 | durable checkpoints |
| langchain-core | 1.7.6 | message/tool types used by LangGraph (no LangChain chains) |
| mlflow-skinny | 3.18.0 | tracking client in workers (the server runs from the official image) |
| opentelemetry-sdk (+ fastapi, sqlalchemy, celery, redis, botocore instrumentation, OTLP exporter) | 1.45.2 | tracing and metrics |
| prometheus-client | 0.26.0 | `/metrics` |

**ML engine** (already installed and tested in the prototype venv)

| Package | Version | Note |
|---|---|---|
| numpy | 2.5.4 | |
| pandas | 3.1.1 | uses the `str` dtype; the prototype is already adapted |
| scipy | 1.18.1 | |
| scikit-learn | 1.9.1 | |
| xgboost | 3.4.1 | needs `libomp` on macOS; in Linux images it is bundled |
| lightgbm | 4.7.0 | optional extra (ADR-017) |
| imbalanced-learn | 0.14.2 | SMOTE |
| shap | 0.54.1 | resolves on 3.12 (brings numba); confirm the arm64 wheel installs in Phase 3 |
| joblib | 1.6.0 | caching, model files |

**Development tools:** pytest 9.2.0, pytest-asyncio, Hypothesis, ruff 0.17.4, mypy 2.4.1, import-linter, pip-audit,
testcontainers (optional), moto (S3 contract tests).

## 3. Frontend (Node 24)

| Package | Version | Note |
|---|---|---|
| next | 16.4.5 | App Router |
| react, react-dom | 19.3.0 (chosen by create-next-app 16.4.5) | |
| typescript | **5.9.3** | not 7.x (ADR-013) |
| tailwindcss, @tailwindcss/postcss | 4.3.5 | |
| shadcn (CLI) | 4.23.0 | components are copied into the repo, so there is no runtime dependency |
| @tanstack/react-query | 5.107.1 | |
| react-hook-form | 7.91.0 | |
| zod | 4.6.7 | |
| @hookform/resolvers | 7.0.3 | |
| recharts | 3.10.1 | charts (Plotly was not needed) |
| openapi-typescript / openapi-fetch | 7.13.0 / 0.17.0 | typed client generated from the API's OpenAPI document |
| eslint / eslint-config-next / typescript-eslint | **9.39.5** / 16.4.5 / 8.72.1 | ESLint 10 is blocked by plugin peers (ADR-013) |
| @playwright/test | 1.65.0 | E2E tests |

## 4. Containers (all with arm64 images, verified)

| Service | Image | Note |
|---|---|---|
| PostgreSQL | `postgres:18-alpine` (18.6) | native `uuidv7()` |
| Redis | `redis:8.2-alpine` | `noeviction` |
| Object storage | `chrislusf/seaweedfs:4.00` | S3 mode; replaces MinIO (ADR-003) |
| MLflow server | `ghcr.io/mlflow/mlflow:v3.18.0` | plus `psycopg` and `boto3` layered on top |
| OTel Collector | `otel/opentelemetry-collector-contrib` (pin in Phase 1) | |
| Prometheus | `prom/prometheus` (pin in Phase 1) | |
| Grafana | `grafana/grafana` (pin in Phase 1) | |
| App images | `python:3.12-slim-bookworm`, `node:24-alpine` bases | multi-stage, non-root, `linux/arm64` + `linux/amd64` builds in CI |

**Not usable:** `minio/minio` (pull access denied on Docker Hub, 7 Nov 2026).

## 5. Compatibility notes and risks

| Risk | Mitigation |
|---|---|
| MLflow client (skinny 3.18) and server (3.18) must match | pin both to the same version; checked in CI |
| LangGraph 1.x API changes between minor versions | pin minor; the graph is wrapped behind our own `AgentRunner` interface |
| SHAP depends on numba, which lags new Python versions | stay on 3.12; SHAP is optional at runtime (feature flag) |
| pandas 3 behaviour changes (`str` dtype, copy-on-write) | the prototype is already adapted; engine tests cover it |
| x86 cloud vs arm64 laptop give slightly different floating-point results | the reproducibility class handles this (`within_tolerance` / `inconclusive` with an environment diff) |
| Docker VM memory (8 GB) | compose memory limits; native apps in development (ADR-014) |
| Celery 5.7 + Redis 8 | resolved together; integration test in Phase 1 |
