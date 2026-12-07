# Architecture

**AutoResearch AI — Autonomous Data Science Agent for Reliable Machine Learning Experimentation**

Status: **Phase 0 draft for review** (7 November 2026). Nothing in this document is implemented yet except the
ML engine prototype (`autoresearch/`), which becomes `packages/engine` in Phase 3.

Related documents: [SYSTEM_DESIGN](SYSTEM_DESIGN.md) · [DATABASE_SCHEMA](DATABASE_SCHEMA.md) ·
[API_DOCUMENTATION](API_DOCUMENTATION.md) · [AGENT_DESIGN](AGENT_DESIGN.md) · [DECISIONS](DECISIONS.md) ·
[DEPENDENCIES](DEPENDENCIES.md) · [ROADMAP](ROADMAP.md)

---

## 1. Goals and non-goals

**Goals**

1. A user can go from an uploaded CSV to a **trustworthy**, reproducible, documented ML result. A natural-language
   objective is optional, and the user approves the plan before anything expensive runs.
2. Results can be trusted. Evaluation boundaries are enforced by construction. Leakage is prevented first, detected
   second and flagged for manual review third. Every run can be reproduced and the rerun is classified.
3. Production-oriented engineering: tenant isolation, authorization at the service layer, async execution,
   observability, migrations, CI, containers.
4. Runs comfortably on a **MacBook Air M4 (16 GB RAM, 10 cores)** for development and demos.

**Non-goals (for the capstone)**

- Microservices, Kubernetes or a service mesh.
- Deep learning, images, text, time-series forecasting.
- LLM-generated code execution of any kind.
- Billing, a public signup funnel, SSO with real enterprise IdPs (the architecture allows OIDC later).
- A claim of production readiness. See [ROADMAP §5](ROADMAP.md#5-what-production-would-still-need).

---

## 2. System context

```mermaid
flowchart LR
    user([Data scientist / student])
    admin([Workspace admin])
    reviewer([Supervisor / reviewer])

    subgraph platform[AutoResearch AI platform]
        web[Web app<br/>Next.js]
        api[API<br/>FastAPI]
    end

    llm[(LLM provider<br/>optional, pluggable)]
    uci[(UCI benchmark<br/>datasets)]
    idp[(OIDC identity provider<br/>later)]

    user -- uploads data, writes objectives,<br/>approves plans, reads reports --> web
    admin -- manages members, audit --> web
    reviewer -- reads reports, reruns --> web
    web -- HTTPS JSON + SSE --> api
    api -. structured prompts,<br/>validated outputs .-> llm
    api -. benchmark import .-> uci
    api -. login .-> idp
```

The platform works **without an LLM**. With no provider configured, objectives are parsed by rules, plans come from
deterministic recommenders, and explanations use templates. That is the default and the test baseline.

---

## 3. Containers (runtime processes)

```mermaid
flowchart TB
    browser[Browser]

    subgraph edge[Edge]
        web[web<br/>Next.js 16 server<br/>:3000]
    end

    subgraph appTier[Application tier - stateless]
        api[api<br/>FastAPI + Uvicorn<br/>:8000]
    end

    subgraph workers[Worker tier - horizontally scalable]
        wagent[worker-agent<br/>Celery queue: agent<br/>LangGraph steps]
        wml[worker-ml<br/>Celery queue: ml<br/>concurrency 1, n_jobs capped]
        wdef[worker-default<br/>Celery queue: default<br/>profiling, reports, retention]
    end

    subgraph data[Data tier]
        pg[(PostgreSQL 18<br/>app DB + langgraph schema<br/>+ mlflow DB)]
        redis[(Redis 8.2<br/>broker, results, pub/sub,<br/>rate limits, cache)]
        s3[(S3-compatible store<br/>SeaweedFS locally<br/>S3 in cloud)]
        mlflow[MLflow 3.18 server<br/>tracking + artifact proxy]
    end

    subgraph obs[Observability - optional profile]
        otel[OTel Collector]
        prom[Prometheus]
        graf[Grafana]
    end

    browser -->|HTTPS| web
    web -->|/api/* rewrite, same origin| api
    browser -. SSE progress events .-> web
    api --> pg
    api --> redis
    api -->|streamed uploads / downloads| s3
    api -->|enqueue| redis
    redis --> wagent & wml & wdef
    wagent --> pg
    wagent -->|enqueue ml jobs| redis
    wml --> pg
    wml --> s3
    wml --> mlflow
    wdef --> pg
    wdef --> s3
    mlflow --> pg
    mlflow --> s3
    wml & wagent & wdef -->|progress events| redis
    api & wml & wagent & wdef -. traces/metrics .-> otel
    otel --> prom --> graf
```

| Container | Responsibility | Scales by | State |
|---|---|---|---|
| `web` | UI, server-side rendering, proxies `/api/*` to `api` (same origin, first-party cookies) | replicas | none |
| `api` | Auth, validation, authorization, CRUD, enqueue jobs, SSE fan-out, downloads | replicas | none (sessions in DB) |
| `worker-agent` | Runs LangGraph nodes; pauses at approval and while ML runs | replicas | checkpoints in PostgreSQL |
| `worker-ml` | Executes approved experiment configs with the engine; logs to MLflow | replicas (1 job each) | none |
| `worker-default` | Dataset validation/profiling, report rendering, retention purge | replicas | none |
| PostgreSQL | Source of truth: users, tenants, datasets, configs, experiments, findings, audit, agent checkpoints | vertical / RDS | durable |
| Redis | Celery broker and result backend, pub/sub for live progress, rate-limit counters, short cache | — | **ephemeral only** |
| S3 store | Original datasets, models, predictions, reports, MLflow artifacts | — | durable |
| MLflow | Parameters, metrics, artifacts, model versions; run IDs linked from `experiments` | — | in PG + S3 |

Redis is **never** the record of experiment history. Every job's status and events are written to PostgreSQL first,
and Redis only carries notifications.

---

## 4. Code structure: a modular monolith

One Python codebase in a `uv` workspace, deployed as several processes. Package boundaries are enforced with
import rules (Ruff `flake8-tidy-imports` banned-api + an import-linter contract in CI).

```mermaid
flowchart LR
    subgraph apps
        A[apps/api]
        W[apps/worker]
        F[apps/web<br/>TypeScript]
    end
    subgraph packages
        C[packages/core<br/>settings, logging, db, storage,<br/>security, tenancy, audit]
        E[packages/engine<br/>ML execution, reliability checks]
        G[packages/agent<br/>LangGraph, tools, LLM adapters]
    end
    A --> C
    A --> G
    W --> C
    W --> E
    W --> G
    G --> C
    G -->|via tool registry only| E
    F -. OpenAPI-generated client .-> A
```

**Allowed dependencies**

- `engine` depends on **nothing** in the platform: pandas, scikit-learn and friends only. It can be tested and used
  on its own, and it is the existing tested prototype.
- `agent` calls `engine` only through registered tools. The LLM adapter cannot import `engine` or `core.db`.
- `api` never imports `engine` training code. It may import engine *schemas* (config models, model registry metadata)
  for validation and cost estimates.
- `web` knows only the HTTP contract.

**Internal layering inside `api` and `worker`**

```
router / task  ->  service  ->  repository  ->  SQLAlchemy models
   (I/O, DTOs)    (authz, rules,   (tenant-filtered
                   transactions,    queries only)
                   audit, enqueue)
```

Authorization is decided in the **service** layer by `authorize(ctx, action, resource)`. Repositories require a
`TenantContext` and always filter by `workspace_id`, so a missing check fails closed.

---

## 5. Key flows

### 5.1 Dataset upload and profiling

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant API as api
    participant S3 as S3 store
    participant PG as PostgreSQL
    participant Q as Redis (queue)
    participant WD as worker-default

    B->>API: POST /projects/{id}/datasets (multipart, Idempotency-Key)
    API->>API: authn, authz(dataset:create), rate limit
    API->>API: stream to temp file, enforce size limit,<br/>compute SHA-256, sniff type
    API->>S3: put ws/{ws}/datasets/{ds}/v{n}/original (opaque key)
    API->>PG: insert dataset + dataset_version(status=validating) + audit
    API->>Q: enqueue validate_and_profile(version_id)
    API-->>B: 202 {dataset, version, status: validating}
    Q->>WD: validate_and_profile
    WD->>S3: get original (read-only)
    WD->>WD: parse limits, schema, type inference,<br/>missing, duplicates, outliers, quality score
    WD->>PG: dataset_profile, findings, version status=ready|rejected
    WD-->>Q: publish event dataset.version.ready
    B->>API: GET /dataset-versions/{id}/profile
```

The original file is **never modified**. Repairs (types, dates, missing tokens) are applied in memory to working
copies during profiling and training, and are recorded as data in the profile.

### 5.2 Agent run with human approval

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant API as api
    participant PG as PostgreSQL
    participant WA as worker-agent
    participant WM as worker-ml
    participant ML as MLflow

    B->>API: POST /projects/{id}/agent-runs {dataset_version_id, objective}
    API->>PG: agent_run(state=INITIALIZATION) + audit
    API->>WA: enqueue agent.advance(run_id)
    WA->>WA: DATASET_ANALYSIS → DATA_VALIDATION →<br/>TASK_UNDERSTANDING → EXPERIMENT_PLANNING
    WA->>PG: steps, tool_calls, experiment_plan v1 (+ cost estimate)
    WA->>WA: HUMAN_APPROVAL: interrupt() — checkpoint saved
    WA->>PG: agent_run.status = awaiting_approval
    B->>API: GET /agent-runs/{id}/plan
    B->>API: POST /agent-runs/{id}/decision {approve, plan_version, plan_hash}
    API->>API: authz(plan:approve), plan_version matches (no stale approval)
    API->>PG: approval row + audit
    API->>WA: enqueue agent.resume(run_id, decision)
    WA->>WA: PREPROCESSING → MODEL_SELECTION
    WA->>PG: experiment(status=queued, config_id, dataset_version_id)
    WA->>WM: enqueue engine.execute(experiment_id)
    WA->>WA: EXPERIMENT_EXECUTION: interrupt() until job finishes
    WM->>ML: params, metrics, artifacts
    WM->>PG: model_runs, findings, status=succeeded
    WM->>WA: enqueue agent.resume(run_id, {experiment: done})
    WA->>WA: EVALUATION → RELIABILITY_VALIDATION → REPORT_GENERATION → COMPLETED
    B-->>API: SSE /agent-runs/{id}/events (live timeline throughout)
```

No worker process ever sits waiting for a human or for another job. Long waits are LangGraph interrupts persisted to
PostgreSQL, so any worker can resume the run, and a crash or restart loses nothing.

### 5.3 Live progress

Workers write each event to `run_events` in PostgreSQL (durable, ordered by `seq`), then publish it to Redis channel
`events:{kind}:{id}`. The API's SSE endpoint first replays rows after `Last-Event-ID` from PostgreSQL, then streams new
ones from Redis. If Redis drops a message, the client reconnects and the replay fills the gap.

---

## 6. Environments and deployment topology

| | Local dev (M4) | Staging-like local | Cloud reference (AWS) |
|---|---|---|---|
| web | native `pnpm dev` (fast file watching) | container | ECS Fargate service / CloudFront |
| api | native `uvicorn --reload` | container | ECS Fargate service behind ALB |
| workers | native `celery` | containers | ECS services (ml on larger tasks), autoscale on queue depth |
| PostgreSQL | container | container | RDS PostgreSQL 18 (Multi-AZ) |
| Redis | container | container | ElastiCache for Redis / Valkey |
| Object store | SeaweedFS container | SeaweedFS container | S3 (SSE-KMS, versioning, lifecycle) |
| MLflow | container | container | ECS service, RDS + S3 backed |
| Observability | optional `obs` profile | `obs` profile | AWS Distro for OTel → AMP / Grafana, CloudWatch logs |
| Secrets | `.env` (git-ignored) | `.env` | Secrets Manager / SSM |

Configuration comes from environment variables, validated at startup by `pydantic-settings`. A missing or invalid
setting stops the process with a clear error. `APP_ENV` is one of `development`, `test`, `staging` or `production`,
and production refuses insecure defaults (debug, wildcard CORS, default secrets).

### 6.1 Resource plan for the MacBook Air M4 (16 GB)

Docker Desktop currently gives its VM **8 GB and 10 CPUs**. Budget (container memory limits):

| Service | Limit | Notes |
|---|---|---|
| postgres | 512 MB | `shared_buffers=128MB` |
| redis | 128 MB | `maxmemory-policy noeviction` for the broker |
| seaweedfs (S3) | 384 MB | single-node `server -s3`; measured ~210 MB idle |
| mlflow | 512 MB | 1 worker, job runner off (ADR-021); measured ~372 MB |
| api | 512 MB | |
| worker-agent | 512 MB | |
| worker-default | 768 MB | profiling large CSVs |
| worker-ml | 3 GB | concurrency 1, `n_jobs` ≤ 4 |
| otel + prometheus + grafana | 640 MB | only with `--profile obs` |
| **Total** | **≈ 6.3–6.9 GB** | leaves headroom inside 8 GB |

In daily development, apps run natively and only `infra` runs in Docker (≈ 1.4 GB), which leaves most RAM for the
browser, the IDE and training. The prototype measured that this Mac's efficiency cores make multithreaded
LightGBM/HistGB **5–15× slower** than parallelising across folds. The engine therefore keeps its "single-threaded
estimators, parallel outer loops" policy, and the ML worker pins `OMP_NUM_THREADS=1`.

---

## 7. Cross-cutting concerns (summary)

| Concern | Approach | Detail |
|---|---|---|
| Validation | Pydantic v2 models at every boundary (HTTP, Celery payloads, tool I/O, LLM output, config files) | API_DOCUMENTATION, AGENT_DESIGN |
| Errors | RFC 9457 `application/problem+json` with stable `code` and `request_id` | API_DOCUMENTATION §2 |
| Request IDs | `X-Request-ID` accepted or generated, carried into logs, Celery headers, events, audit | SYSTEM_DESIGN §8 |
| Logging | structlog JSON, one event per line, no secrets or dataset values | SYSTEM_DESIGN §8 |
| Tracing / metrics | OpenTelemetry SDK (FastAPI, SQLAlchemy, Celery, httpx instrumentation) → Collector → Prometheus | SYSTEM_DESIGN §8 |
| Security | Argon2id, short JWT access + rotating refresh in httpOnly cookies, CSRF double-submit, RBAC per workspace, tenant-filtered repositories, upload hardening | SYSTEM_DESIGN §6 |
| Reproducibility | Immutable, hashed, versioned configs; dataset SHA-256; environment + code commit captured; reruns classified | SYSTEM_DESIGN §4 |
| Leakage | Prevention by construction, detection checks, warnings with evidence, manual-review items | SYSTEM_DESIGN §3 |
| Migrations | Alembic only; `alembic upgrade head` runs as a one-off job before api/workers start | DATABASE_SCHEMA §5 |

---

## 8. Mapping the existing prototype into the platform

The prototype is a working, tested, leak-safe engine (17 tests; Bank F1 0.671, Wine R² 0.525). It is **reused**, not
rewritten (ADR-004).

| Prototype module | Becomes | Exposed to the agent as tool |
|---|---|---|
| `autoresearch/profiler.py` | `engine.profiling` | `dataset_profile`, `feature_analysis`, `task_classifier` |
| `autoresearch/imputation.py`, `preprocessing.py` | `engine.preprocessing` | `preprocessing_planner` |
| `autoresearch/models.py` | `engine.registry` | `model_recommender` |
| `autoresearch/runner.py`, `evaluation.py` | `engine.execution`, `engine.metrics` | `experiment_executor`, `model_evaluator`, `model_comparator` |
| `autoresearch/reliability.py` | `engine.reliability` | `leakage_scan`, `reproducibility_checker` |
| `autoresearch/report.py` | `engine.reporting` | `report_generator` |
| `autoresearch/tracking.py` | replaced by `core` DB records + MLflow | — |
| `autoresearch/agent.py` | replaced by the LangGraph graph | — |
| `app.py` (Streamlit) | `prototype/` kept runnable until `apps/web` reaches parity (end of Phase 6), then retired | — |
| `baseline/`, `scripts/evaluate.py`, `scripts/imputation_study.py` | `research/` | — |

Gaps to close in the engine (Phases 3–4): PR-AUC, residual diagnostics, SHAP, temporal-leakage and
feature-selection-leakage checks, custom validated scoring objectives, a typed config v1 schema, structured findings
with severity and evidence, cooperative cancellation, and progress callbacks.
