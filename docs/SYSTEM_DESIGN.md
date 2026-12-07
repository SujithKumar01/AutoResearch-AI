# System design

Status: **Phase 0 draft for review.** Detailed design of the subsystems summarised in [ARCHITECTURE](ARCHITECTURE.md).
In later phases, sections of this file become their own documents (ML_METHODOLOGY, DATA_LEAKAGE_STRATEGY,
REPRODUCIBILITY, SECURITY, TESTING, DEPLOYMENT).

---

## 1. ML execution engine

**Input:** `ExperimentConfigV1` + a read-only dataset file + a `RunContext` (cancel flag, progress callback, MLflow
client or a no-op client). **Output:** `ExperimentResult` (model runs, selection, findings, diagnostics, artifacts to
upload). The engine has no knowledge of HTTP, the database or Celery.

**Evaluation boundary (enforced by construction)**

```mermaid
flowchart LR
    D[(dataset version<br/>read-only)] --> R[type repair<br/>in memory]
    R --> S{split<br/>stratified / group / temporal<br/>seeded}
    S -->|train 80%| T[training set]
    S -->|test 20%| H[(held-out test<br/>sealed)]
    T --> CV[CV folds]
    CV --> P[Pipeline per fold:<br/>impute → scale → encode → SMOTE? → model]
    P --> SEL[tuning, ensemble members,<br/>threshold, winner<br/>chosen on CV only]
    SEL --> FIT[refit winner<br/>on all training rows]
    FIT --> E[score once on test]
    H --> E
```

The test set object is only reachable by `final_evaluation()`, which can be called once per experiment. A second call
raises an error. Unit tests assert that selection functions never receive test indices.

**Model registry** (task compatibility, bounded spaces, budget weights):

| Classification | Regression |
|---|---|
| DummyClassifier (always included) | DummyRegressor (always included) |
| Logistic Regression | Linear Regression, Ridge |
| Decision Tree | Decision Tree Regressor |
| Random Forest | Random Forest Regressor |
| Extra Trees | Extra Trees Regressor |
| HistGradientBoosting | HistGradientBoosting Regressor |
| XGBoost | XGBoost Regressor |
| LightGBM (optional extra, already in the prototype) | LightGBM (optional extra) |
| Top-k soft-voting ensemble | Top-k averaging ensemble |

**Metrics**

- Classification: accuracy, balanced accuracy, precision, recall, F1, ROC-AUC, **PR-AUC**, confusion matrix.
- Regression: MAE, RMSE, R², **residual diagnostics** (residual vs predicted, distribution, largest errors).
- Custom objectives (validated): F-beta, recall at a minimum precision, precision at a minimum recall.

**Explainability:** permutation or impurity importance for all models; SHAP (TreeExplainer for tree models, Linear
for linear models) on at most 1,000 test rows, precomputed by the worker.

**Budgets:** the planner estimates fits and time (see AGENT_DESIGN §4.5). The worker enforces `max_wall_minutes` with
a soft limit (finish the current model, skip the rest, mark them `skipped_budget`) and a hard Celery time limit.

**Selection is never silently changed.** The primary metric, its direction and the basis (`cv_mean_on_training_data`)
are part of the config and the result. If a model can't produce a required metric (e.g. no probabilities for
ROC-AUC), the result records it and the model is excluded with a reason, never quietly switched.

---

## 2. Dataset management

### 2.1 Upload pipeline

1. The API streams the body to a temporary file with a hard byte limit (`413` when exceeded), computing SHA-256 while
   streaming.
2. Type sniffing on the first 64 KB:
   - reject NUL bytes and zip/office/executable signatures
   - require decodable text
   - extension allowlist
3. The filename is sanitised (basename, NFKC, allowlisted characters, ≤ 120 chars) and stored as display metadata
   only. The S3 key is `ws/{workspace_id}/datasets/{dataset_id}/v{n}/{uuid}`.
4. If the same SHA-256 already exists in the workspace, a new version is still created (the history is the user's),
   but it can share the object (reference count on the artifact).
5. `worker-default` validates and profiles:
   - delimiter and encoding detection
   - row and column limits
   - header sanity: duplicate or empty names are renamed and recorded
   - per-column statistics

### 2.2 Profiling contents

- Schema and inferred types, with the prototype's repair rules (numbers as text, missing markers, 0/1 flags, dates,
  IDs, constants, free text). Each repair has a reason.
- Missing values per column and pattern (co-missingness), duplicates (exact rows), cardinality (high-cardinality
  categoricals), outliers (IQR rule and robust z-score, counts only), target distribution per candidate target.

### 2.3 Data-quality score

Start at 100 and subtract a capped penalty for each rule. Every deduction is stored with its evidence, so the score
can always be explained.

| Rule | Penalty | Cap |
|---|---|---|
| Overall missing cells | 0.5 × missing % | 20 |
| Columns > 50% missing | 3 per column | 15 |
| Exact duplicate rows | 1 × duplicate % | 10 |
| Constant columns | 2 per column | 10 |
| ID-like columns | 1 per column | 5 |
| High-cardinality categoricals (> 50% unique) | 2 per column | 10 |
| Columns needing type repair | 1 per column | 5 |
| Rows per feature < 10 | 10 | 10 |
| Severe class imbalance for the chosen target (< 5% minority) | 10 | 10 |
| Columns with > 5% extreme outliers | 1 per column | 5 |

Bands: ≥ 85 good, 70–84 fair, < 70 needs attention. The score describes the data, not the model. A low score never
blocks a run.

### 2.4 Immutability, versioning and retention

- Originals are write-once. All repairs and transformations happen in memory or in derived artifacts.
- Versions are immutable after `ready`. A "new version" means a new upload.
- Deletion is soft at first, then a purge job removes the S3 objects and rows after `retention_days` (default 30).
  Purge is audited. Experiments that used a purged version keep their metadata and fingerprint, marked
  "dataset purged".
- Workspace limits (configurable): storage quota, dataset count, max file size.

---

## 3. Data-leakage strategy

The four layers are kept separate, both in the code and in the UI:

| Layer | Meaning | Examples |
|---|---|---|
| **1. Prevention** | Mistakes made impossible by construction | All preprocessing inside the Pipeline; SMOTE only on training folds; test set sealed; tuning/threshold/ensemble chosen by CV; target removed from features; imputation fitted per fold |
| **2. Detection** | Statistical tests that find likely leakage | Single-feature predictive power; train/test duplicate overlap; suspiciously high performance vs baseline; identifier detection; temporal ordering checks |
| **3. Warnings** | Risks that are not proof | Near-duplicate rows; column names suggesting post-outcome data (`duration`, `*_after`, `outcome_*`, `refund`, `cancel_date`); very high single-feature correlation below the fail threshold |
| **4. Manual review** | Things only a human can decide | "Was this column known at prediction time?"; "Do rows from the same customer appear in both sets?"; "Is the split realistic for deployment?" |

**Detections in scope**

| Risk | Method | Severity |
|---|---|---|
| Target leakage / proxy | each feature alone, 5-fold CV, depth-limited tree; AUC or balanced accuracy ≥ 0.97, R² ≥ 0.95 | critical |
| Target copy / transform | exact or monotone mapping test between a feature and the target | critical |
| Preprocessing before splitting | structural: pipeline inspection confirms all fitted transformers are inside the CV pipeline | high (prevented) |
| Duplicate train/test records | row hashing across the split | > 1%: medium, > 10%: high |
| Identifier leakage | unique-per-row, monotone with row order, name patterns (`id`, `uuid`, `key`) | medium |
| Post-outcome features | name patterns + "much stronger than all others" → **manual review** (cannot be proven statistically) | manual |
| Temporal leakage | if a `time_column` is set: train rows must precede test rows; feature timestamps after the event time are flagged | high |
| Improper CV | grouped data split without groups (repeated entity IDs) → warn and suggest group split | medium |
| Validation/test contamination | indices audit: selection code never saw test indices | critical (prevented + asserted) |
| Feature-selection leakage | selection only allowed as a pipeline step; a standalone selector before CV is rejected by config validation | prevented |
| Suspiciously high performance | test score near perfect, or far above the CV score, or a jump vs baseline that is implausible for the domain | medium |
| Incorrect target handling | target in features, label encoding consistent between train and test, regression target not numeric | critical |

**Claim:** the platform reduces and exposes common leakage. It **does not guarantee** the absence of leakage. Semantic
leakage, such as Bank Marketing's `duration`, can only be confirmed by domain knowledge. The report always says so.

**Testing:** a suite of intentionally corrupted datasets (`tests/ml_reliability/corrupted/`) covers each row of the
table above, with expected findings asserted (code, severity, evidence fields).

---

## 4. Reproducibility

**Recorded per experiment:**

- dataset SHA-256 and version, feature schema, target definition
- split strategy, seed and **test-index hash**
- all seeds
- the full immutable config and its hash
- final model parameters
- library versions (the full `uv.lock` hash plus key packages), Python version
- OS, CPU architecture and model, RAM
- container image digest, git commit
- timestamps, duration, and all results

**Rerun:** creates a new experiment with the same `config_id` and `dataset_version_id` (`rerun_of` set). On
completion a `reproducibility_check` is classified:

| Class | Rule |
|---|---|
| **Exact** | Same environment fingerprint; every metric identical (bitwise) and predictions hash identical |
| **Within tolerance** | Every metric within tolerance (default abs 1e-6 or rel 1e-4) and the same winning model |
| **Different** | Any metric outside tolerance, or a different winner |
| **Inconclusive** | Either run failed or was cut by budget, the dataset was purged, or the environment changed (packages, Python, CPU architecture) **and** results differ. You cannot tell whether code or environment caused it. |

Each classification stores its reasons and the diffs. Cross-architecture reruns (arm64 laptop vs amd64 cloud) are
expected to be "within tolerance" at best, and the report says why.

---

## 5. Background execution

| Queue | Worker | Tasks | Concurrency (M4 dev) | Time limits (soft / hard) | Retries |
|---|---|---|---|---|---|
| `ml` | worker-ml | `engine.execute`, `engine.rerun`, `engine.same_seed_check` | 1 (prefork), `n_jobs ≤ 4` | budget / budget + 5 min | **none** automatic (deterministic); infra errors before start: 3× |
| `agent` | worker-agent | `agent.advance`, `agent.resume` | 4 | 2 min / 5 min per node | infra errors 3× exp. backoff with jitter |
| `default` | worker-default | `dataset.validate_profile`, `report.render`, `retention.purge`, `outbox.dispatch` | 2 | 10 / 15 min | 3× |

- `acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`: a crashed worker's job is
  redelivered rather than lost. Combined with idempotent handlers (status checks, unique keys), this gives
  at-least-once delivery with safe replays.
- **Transactional outbox:** the API writes the experiment row and an `outbox` row in the same transaction, and a
  dispatcher publishes to Celery. A crash between "row saved" and "job sent" therefore can't strand a job.
- **Cancellation:** a flag in the DB and Redis. The engine checks it between fits and CV folds, so the cancel is
  cooperative. After a grace period, `revoke(terminate=True)` stops the job.
- **Health:**
  - Celery `inspect ping` from `/readyz` on the worker sidecar
  - a heartbeat key per worker in Redis (TTL 30 s)
  - metrics: queue length, task runtime, failures
- **Resource limits:** container memory limits, `max_memory_per_child` for the ML worker, and the row cap
  (`max_rows`) for training.
- **Scaling:** add workers per queue; the ML queue scales independently of the API.

---

## 6. Security and multi-tenancy

**Authentication**

- Argon2id (`argon2-cffi`, RFC 9106 low-memory profile: m = 64 MiB, t = 3, p = 4; benchmarked on the M4 to about
  250 ms). Rehash on login when the parameters change.
- Access JWT: HS256 now, RS256/EdDSA when OIDC arrives; 15 min; claims `sub`, `sid`, `iat`, `exp`, `jti`.
- Refresh token: opaque, 256-bit, stored hashed, rotating, with reuse detection (the whole family is revoked).
- Cookies: `HttpOnly; Secure; SameSite=Lax; Path=/`. CSRF uses a double-submit token on unsafe methods.
- Lockout: exponential backoff per account and IP. All auth events are audited.
- OIDC (Authorization Code + PKCE) through `user_identities`: designed now, implemented as a stretch goal.

**Authorization (RBAC per workspace)**

| Action | viewer | member | admin | owner |
|---|---|---|---|---|
| read projects, datasets, experiments, reports | ✓ | ✓ | ✓ | ✓ |
| upload, run, approve plans, rerun, update findings | | ✓ | ✓ | ✓ |
| delete projects/datasets, manage members, read audit | | | ✓ | ✓ |
| delete workspace, transfer ownership | | | | ✓ |

**Tenant isolation**

- Every service method takes a `TenantContext(user_id, workspace_id, role)`. Repositories add
  `WHERE workspace_id = :ws` and composite FKs prevent cross-tenant references (DATABASE_SCHEMA §4).
- Workers receive only IDs and rebuild the context from the DB; payloads from the queue are not trusted.
- S3 keys are prefixed by workspace, and the storage adapter refuses keys outside the context's prefix.
- Optional PostgreSQL RLS in Phase 8 (defence in depth).
- Security tests check cross-workspace access on **every** endpoint, generated from the route table.

**Other controls**

- CORS: allowlist of the web origin only (same origin through the Next.js rewrite in normal use).
- Security headers: CSP, HSTS (in production), `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`.
- Input: Pydantic `extra="forbid"`, length limits, enums.
- Secrets: environment variables from a git-ignored `.env` locally and Secrets Manager in the cloud. `.env.example`
  contains no real values. `gitleaks` runs in CI. Settings refuse default secrets when `APP_ENV=production`.
- Artifacts:
  - models are joblib files, which are **unsafe to load from untrusted sources**
  - the platform only loads artifacts it wrote, verified by SHA-256 from the DB
  - downloads warn users, and uploaded models are never accepted
- Logging hygiene: no passwords, tokens, cookies or dataset cell values. Emails are hashed in logs.
- Dependencies: `pip-audit` / `uv` audit, `pnpm audit`, and Trivy for images in CI; Dependabot.

**Threats explicitly considered** (summary of the STRIDE review, to be expanded in SECURITY.md)

- **Spoofing:** stolen refresh token → rotation and reuse detection.
- **Tampering:** stale or forged approval → plan hash and version checks.
- **Repudiation:** audit log.
- **Information disclosure:**
  - IDOR → 404 cross-tenant plus composite FKs
  - storage paths → never returned
  - LLM data exposure → no raw rows by default
- **Denial of service:**
  - huge or zip-bomb uploads → byte limits and sniffing
  - expensive configs → budgets and per-workspace concurrency
- **Elevation of privilege:** role checks in services; owner-only actions.
- **Prompt injection** via column names or objectives: the LLM has no write tools, and its outputs are validated
  and clamped.

---

## 7. Conventional workflow comparison (RQ2)

The "conventional" arm is an independent implementation in `research/conventional/` of what a careful practitioner
writes by hand:

- the same dataset version, target and train/test split (same seed and indices)
- `SimpleImputer` + `OneHotEncoder` + `StandardScaler` in a Pipeline
- the same candidate models with a tuning budget **matched in number of fits**
- the same primary metric and test evaluation

It is deliberately *not* a straw man, because a leaky or untuned baseline would inflate the agent's advantage.

Compared on:

- test performance (with paired bootstrap confidence intervals on the shared test set)
- wall time and CPU time
- number of fits
- reproducibility class on rerun
- leakage findings detected on the same injected datasets
- workflow effort: number of user decisions and lines of code the user would write
- report completeness: checklist of 20 items (data description, split, metric reason, baseline, CV spread, checks,
  environment…)

The protocol is fixed **before** the runs and recorded in `research/protocol.md`, and results are reported whichever
way they come out.

---

## 8. Observability

| Signal | Implementation |
|---|---|
| Logs | structlog JSON → stdout. Fields: `ts, level, event, service, env, request_id, trace_id, span_id, user_id_hash, workspace_id, run_id`. |
| Correlation | `X-Request-ID` → contextvar → logs, Celery headers, `run_events`, `audit_logs`. W3C `traceparent` propagated web → api → celery. |
| Traces | OpenTelemetry SDK, auto-instrumentation for FastAPI, SQLAlchemy, Celery, Redis, httpx, botocore; custom spans per agent node, tool and model fit. OTLP → Collector. |
| Metrics | `prometheus-client`: HTTP latency histogram and error rate by route; queue length; task duration and failures by task; `experiment_duration_seconds`; `model_fit_seconds{model}`; `model_training_failures_total`; worker heartbeats; DB pool in use / waiting; storage bytes per workspace; process CPU and RAM. |
| Dashboards | Grafana provisioned: API, Workers & Queues, Experiments, Agent, Storage & DB. |
| Alerts (Phase 8) | API 5xx rate > 2% for 5 min; p95 latency > 1 s; queue age > 10 min; worker heartbeat missing; failed runs > 20% over 1 h; DB connections > 80%; storage > 80% of quota. |
| Error tracking | `ErrorReporter` hook interface (no-op default; Sentry-compatible adapter optional). |
| Health | `/healthz` (liveness), `/readyz` (dependencies + migration head), worker readiness via heartbeat. |

---

## 9. Testing strategy (summary; TESTING.md in Phase 8)

| Level | Tooling | Examples |
|---|---|---|
| Unit | pytest, Hypothesis for config validation | engine functions, quality score rules, tool I/O, authz matrix, plan hashing |
| Integration | pytest + Docker services (testcontainers or the compose `infra` profile) | API ↔ PostgreSQL (migrations, tenant filters), worker ↔ Redis, storage adapter ↔ SeaweedFS, engine ↔ MLflow, agent ↔ checkpointer |
| End-to-end | Playwright against the compose stack | register → project → upload → profile → agent plan → approve → run → results → report → rerun |
| Security | pytest + generated route matrix | unauthenticated access, cross-tenant IDs on every route, CSRF, oversized/malicious uploads, path-traversal filenames, invalid configs, stale approvals |
| ML reliability | corrupted dataset suite | each leakage type, train/test contamination, preprocessing order, reproducibility, metric correctness vs hand-computed values |
| Static | Ruff, MyPy (strict on `core`, `agent`), ESLint, `tsc --noEmit` | |

No mocks for the things under test. External services are real containers in integration tests. LLM calls use a
recorded fake provider with fixed outputs.
