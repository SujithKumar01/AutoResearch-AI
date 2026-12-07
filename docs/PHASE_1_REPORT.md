# Phase 1 report: infrastructure foundation

Date: 7 November 2026 · Status: **complete, awaiting review**. All results below were run and observed on the
MacBook Air M4, not assumed.

## 1. Completed functionality

| Area | What works now |
|---|---|
| Python workspace | One `uv` workspace (`packages/core`, `apps/api`, `apps/worker`) plus the prototype as a dependency group; 123 packages locked in `uv.lock`; Python 3.12.12 |
| Configuration | `AR_*` environment settings validated at startup. Missing values stop the process. Production refuses placeholder secrets, wildcard or http CORS, API docs and DEBUG logging. `make env` creates `.env` with random secrets (mode 600). |
| Logging | JSON logs (structlog) with service, env and request ID; standard-library logs (uvicorn, celery) routed through the same format; sensitive keys redacted |
| Request IDs | Accepted from `X-Request-ID` when safe, otherwise generated. Echoed in every response and error body, carried into Celery tasks. |
| Database | PostgreSQL 18.6 with least-privilege roles (owner for migrations, app for DML, separate mlflow database). Alembic migration 0001: users, workspaces, members, audit log; `uuidv7()` keys; the audit log is append-only (trigger + grants). |
| API | FastAPI app factory: `/healthz`, `/readyz` (database, migration head, Redis, S3 checked concurrently with timeouts, no leaked error messages), `/metrics` (Prometheus, private network only), `/api/v1/meta`, OpenAPI at `/api/v1/openapi.json`, Swagger at `/api/docs`; RFC 9457 problem+json for 404/422/500; security headers; strict CORS |
| Workers | Celery with `ml`, `agent` and `default` queues; routing by task-name prefix; acks-late, reject-on-lost, prefetch 1, JSON only (no pickle), time limits; `system.ping` task |
| Object storage | SeaweedFS S3 with credentials generated from `.env`; storage adapter with workspace-prefix guard; buckets `autoresearch` and `mlflow-artifacts` |
| MLflow | 3.18 server on PostgreSQL + S3, host-header allowlist, job runner off |
| Docker | `infra` profile (4 services) and `app` profile (migrate, api, 3 workers, web). Health checks on every long-running service; memory limits; ports on 127.0.0.1 only. App images are non-root (uid 10001) with no `.env` inside; Python image read-only. |
| Web | Next.js 16.4.5 + React 19.3 + Tailwind 4 + shadcn/ui; `/api/v1` proxied to the API (same origin); a typed client generated from OpenAPI; **System status** page (live dependency checks) and an overview page |
| CI | GitHub Actions: Python lint/types/tests + OpenAPI drift, integration tests against the compose stack, web lint/types/build + types drift, gitleaks + pip-audit + npm audit, image build + Trivy scan. All actions pinned to commit SHAs. |

## 2. Tests executed and results

| Check | Command | Result |
|---|---|---|
| Unit tests (platform, 38) + prototype tests (17) | `make test` | **55 passed** |
| Integration tests (real PostgreSQL, Redis, S3, Celery worker) | `make test-integration` | **6 passed**: migrations up → down → up; app role cannot UPDATE the audit log or CREATE tables; the audit log refuses DELETE even for the owner; S3 round trip + cross-workspace refusal; `/readyz` all green; ping through a real worker over Redis |
| Lint / format | `make lint` | clean |
| Types (MyPy strict) | `make typecheck` | clean (23 files) |
| Web | `npm run lint`, `typecheck`, `build` | clean; `/status` is partially prerendered |
| End to end (native) | browser path checked with curl | `/readyz` 200; `/api/v1/meta` through the web proxy 200 with the request ID preserved; status page shows all 4 dependencies ready |
| Failure path | Redis stopped | `/readyz` → **503** naming `redis: ConnectionError`; the status page shows "not ready"; back to 200 after restart |
| Full container stack | `make stack-up` | all 9 services healthy; migrate exited 0; ping answered by a containerised worker; about 1.1 GB RAM in total at idle |
| Dependency audit | pip-audit, `npm audit --omit=dev` | **0 known vulnerabilities** (after moving the shadcn CLI to dev dependencies) |
| Prototype | Streamlit health on :8502 + an engine run | still working |

**Not run:** the GitHub Actions workflow itself. There's no remote repository and nothing is committed. Its YAML is
valid, every action tag was resolved to an existing commit, and each step's command was run locally except gitleaks
and Trivy.

## 3. Files created or modified

- **Root:**
  - created: `pyproject.toml`, `uv.lock`, `.python-version`, `Makefile`, `.env.example`, `.dockerignore`, `conftest.py`
  - local only and git-ignored: `.env`
  - removed: `pytest.ini` (its settings moved into `pyproject.toml`)
  - modified: `.gitignore`
- **packages/core:** `pyproject.toml`, `alembic.ini`, `src/autoresearch_core/{settings,logging,context,db,storage,bootstrap}.py`,
  `models/{identity,audit}.py`, `migrations/{env.py,script.py.mako,versions/20261107_0001_identity_and_audit.py}`, tests (2 files)
- **apps/api:** `pyproject.toml`, `src/autoresearch_api/{main,errors,middleware,health,resources}.py`, `routers/meta.py`, tests
- **apps/worker:** `pyproject.toml`, `src/autoresearch_worker/{celery_app,tasks}.py`, tests
- **apps/web:** a Next.js app (scaffolded, then edited: `next.config.ts`, `src/app/{layout,page,providers}.tsx`,
  `src/app/status/*`, `src/lib/api/{client.ts,schema.d.ts}`, `openapi.json`, shadcn components, `README.md`, `.dockerignore`)
- **infra:** `compose/compose.yaml`, `compose/postgres/init.sh`, `compose/seaweedfs/entrypoint.sh`,
  `docker/{python,web,mlflow}.Dockerfile`
- **scripts:** `init_env.py`, `export_openapi.py`
- **tests/integration/test_infrastructure.py**
- **.github/workflows/ci.yml**
- **docs:** this report; ADR-018 to ADR-022 in `DECISIONS.md`; updates to `DEPENDENCIES.md`, `ARCHITECTURE.md`,
  `ROADMAP.md`, `README.md`

**Not touched:** prototype code (`autoresearch/`, `app.py`, `scripts/run_experiment.py` etc., `tests/test_pipeline.py`).

## 4. Architecture decisions in this phase

- ADR-018: Ollama as the free, local, optional LLM.
- ADR-019: npm instead of pnpm.
- ADR-020: the prototype stays in place until there is a git commit.
- ADR-021: MLflow job runner off (memory).
- ADR-022: host ports.

Also:
- Unexpected exceptions are converted to problem+json inside the request middleware, so even a 500 carries its request ID.
- `psycopg` 3 is the single PostgreSQL driver (sync and async), so `asyncpg` was dropped.
- Next.js rewrites are build-time, so the web image takes `API_INTERNAL_URL` as a build argument.

## 5. Problems met and how they were fixed

| Problem | Cause | Fix |
|---|---|---|
| MLflow container restarted silently (exit 0) | non-root user with no writable home | image creates the user with a home directory |
| MLflow killed under 512 MB | 3.18's job runner starts ~8 processes | job runner disabled (372 MB now) |
| 500 responses had no request ID | Starlette handles `Exception` outside custom middleware | handled inside `RequestContextMiddleware` |
| `/metrics` test treated a documentation IP as public | Python counts 203.0.113.0/24 as private | test uses a real public address |
| Request ID missing in eager Celery tasks | headers sit in `request.headers` when run eagerly | read both locations |
| TypeScript narrowed `response` to `never` | the spec declares no error body for the route | read the status before narrowing |
| `pip-audit --strict` crashed | it builds its own venv; `ensurepip` aborted | audit the pinned list with `--no-deps --disable-pip` |
| 6 npm advisories (low/moderate) | the shadcn CLI was a runtime dependency | moved to devDependencies; runtime audit is 0 |

## 6. Security considerations

- No credentials in the repository. `.env` is generated with random 32-byte secrets and excluded from git and from
  every image (checked).
- Database least privilege: the app role cannot change schemas or rewrite audit history, and the owner cannot delete
  audit rows either (trigger).
- Readiness errors show only the exception type, never hosts or credentials. 500s show no internals.
- All published ports bind to 127.0.0.1. `/metrics` refuses non-private clients. Containers run as non-root with
  `no-new-privileges`, and the Python image is read-only.
- JSON-only Celery serialisation (no pickle). Request IDs are validated before being logged or echoed (no header or
  log injection).
- CI actions pinned by commit SHA (supply-chain protection).

## 7. Known issues

- **No git commit yet.** CI can't run until the code is pushed. The prototype move (planned for Phase 1) is deferred to
  Phase 3 for the same reason.
- OpenTelemetry tracing is not wired in yet. Logs, request IDs and Prometheus metrics are in place. Traces, the
  Collector, Prometheus and Grafana containers are Phase 8 (planned earlier as "basic" in Phase 1).
- No worker heartbeat key yet; worker health uses `celery inspect ping` per node.
- The workspace "at least one owner" trigger arrives with membership management in Phase 2.
- Starlette prints a deprecation warning about `httpx` in its TestClient (harmless; it will be revisited when FastAPI
  updates).
- The Mermaid diagrams are still not machine-validated.
- `next/font/google` downloads fonts at build time, so offline builds fail.

## 8. Next: Phase 2 plan (authentication and data management)

1. Migration 0002:
   - `auth_sessions`, `user_identities`, `projects`, `datasets`, `dataset_versions`, `dataset_profiles`,
     `artifacts`, `outbox`
   - composite tenant foreign keys and immutability triggers
2. Auth:
   - register, login, refresh rotation with reuse detection, logout, me
   - Argon2id, httpOnly cookies, CSRF double-submit
   - login rate limits and lockout
   - audit events
3. Workspaces and RBAC:
   - personal workspace on registration, members and roles
   - `authorize()` in services, tenant-filtered repositories
   - **cross-tenant tests generated for every route**
4. Projects CRUD with cursor pagination and `Idempotency-Key`.
5. Dataset upload:
   - streamed with size limit, SHA-256, type sniffing, filename sanitising
   - S3 under the workspace prefix
   - versions, a profiling job on the `default` queue (reusing the prototype profiler), the quality score with its
     breakdown, preview
6. Web:
   - sign-in and sign-up pages, workspace switcher, projects list
   - Dataset Studio: upload, versions, preview, profile, warnings
7. Tests: unit, integration, security (unauthenticated, cross-tenant, oversized/malicious uploads, path-traversal
   filenames), and a first Playwright journey.
