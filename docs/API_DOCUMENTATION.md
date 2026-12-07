# API contracts (v1)

Status: **Phase 2 implemented for §3.1–3.5** (health, auth, users, workspaces, members, audit log, projects, datasets); §3.6–3.10 arrive in Phases 3–7. FastAPI generates the OpenAPI 3.1 document from the Pydantic models, served at
`/api/v1/openapi.json` with interactive docs at `/api/docs`, which are disabled in production unless enabled. The web
client is generated from it with `openapi-typescript` + `openapi-fetch`, so frontend types can't drift from the backend.

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. A breaking change means `/api/v2`; additive changes stay in v1. |
| Format | JSON, UTF-8, `snake_case` fields. Times are ISO 8601 UTC (`2026-11-07T12:00:00Z`). IDs are UUID strings. |
| Auth | Cookie `ar_access` (JWT, 15 min) + `ar_refresh` (opaque, 14 days, rotating), both `HttpOnly; Secure; SameSite=Lax`. Programmatic `Authorization: Bearer <api-key>` is reserved for later. |
| CSRF | Mutating requests with cookie auth must send `X-CSRF-Token` equal to the `ar_csrf` cookie (double-submit). Checked by middleware. |
| Request ID | Client may send `X-Request-ID` (≤ 64 chars, `[A-Za-z0-9-]`); otherwise the server generates one. It is always echoed in the response header and in error bodies. |
| Idempotency | `POST` endpoints that create jobs or upload files accept `Idempotency-Key` (UUID). The same key and body within 24 h returns the original response. The same key with a different body returns `409 idempotency_conflict`. |
| Concurrency | Resources carry `version` / `ETag`. Updates send `If-Match`, and a mismatch returns `412`. Approvals must also quote `plan_version` and `plan_hash`. |
| Pagination | Cursor-based: `?limit=1..100 (default 20)&cursor=<opaque>`, response `{"items": [...], "next_cursor": "..." \| null}`. Sorted newest first unless `sort=` is given (allowlisted fields). |
| Filtering | Explicit allowlisted query parameters only (e.g. `status=succeeded&workflow=agent`). |
| Async work | Returns `202 Accepted` with the created resource (`status: queued`) and `Location`. Progress via polling or SSE. |
| Tenancy | A resource in another workspace returns **404** (never 403), so existence is not leaked. |
| Storage | Responses never contain S3 keys, bucket names, file-system paths, stack traces or secrets. |
| Rate limits | Responses carry `RateLimit-Limit/Remaining/Reset` headers. Exceeding returns `429` with `Retry-After`. |

### Rate limits (defaults, configurable)

| Scope | Limit |
|---|---|
| `POST /auth/login`, `/auth/register` | 10 / min per IP, plus 5 failures → exponential lockout per account |
| Dataset uploads | 30 / hour per user |
| Experiment / agent-run creation | 30 / hour per workspace; max 2 running per workspace (more wait in the queue) |
| Other authenticated requests | 600 / min per user |

---

## 2. Errors (RFC 9457 Problem Details)

```json
HTTP/1.1 422 Unprocessable Content
Content-Type: application/problem+json

{
  "type": "https://autoresearch.dev/problems/validation_error",
  "title": "Request validation failed",
  "status": 422,
  "code": "validation_error",
  "detail": "1 field is invalid.",
  "request_id": "01JC9Z6Q4V5R8K2N3M7T1W0XYZ",
  "errors": [
    {"loc": ["body", "config", "evaluation", "test_size"], "msg": "must be between 0.05 and 0.5", "type": "value_error"}
  ]
}
```

| HTTP | `code` examples |
|---|---|
| 400 | `bad_request`, `unsupported_file_type`, `csv_parse_error` |
| 401 | `not_authenticated`, `token_expired` |
| 403 | `forbidden` (inside your own workspace, role too low), `csrf_failed` |
| 404 | `not_found` |
| 409 | `conflict`, `idempotency_conflict`, `invalid_state_transition`, `stale_plan` |
| 412 | `precondition_failed` |
| 413 | `payload_too_large` |
| 422 | `validation_error`, `config_invalid`, `task_target_mismatch` |
| 429 | `rate_limited` |
| 500 | `internal_error` (no details; look up by `request_id`) |
| 503 | `dependency_unavailable` |

---

## 3. Endpoints

Roles: **V** viewer, **M** member, **A** admin, **O** owner (each includes the ones before it). "Self" means your own account.

### 3.1 Health and operations (no auth; not under `/api/v1`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/healthz` | Liveness: process is up. Always cheap. |
| GET | `/readyz` | Readiness: PostgreSQL, Redis, object store and migrations at head. `503` with per-dependency status if not ready. |
| GET | `/metrics` | Prometheus metrics. Bound to the internal network only and never exposed publicly. |

### 3.2 Auth

| Method | Path | Body → Response | Notes |
|---|---|---|---|
| POST | `/auth/register` | `{email, password, display_name}` → `201 User` | Creates a personal workspace. Password ≥ 12 chars, checked against a breached-password list (k-anonymity range check, optional). |
| POST | `/auth/login` | `{email, password}` → `200 User` + cookies | Same error for unknown email and wrong password; constant-time verify. |
| POST | `/auth/refresh` | — → `204` + rotated cookies | Reusing a rotated token revokes the whole family. |
| POST | `/auth/logout` | — → `204` | Revokes the session. |
| GET | `/auth/csrf` | — → `204` + `ar_csrf` cookie | |
| GET | `/auth/me` | → `Me {user, workspaces: [{id, name, role}]}` | |
| GET | `/auth/oidc/{provider}/start`, `/callback` | | Phase 8 stretch; architecture only. |

### 3.3 Users and workspaces

| Method | Path | Role | Notes |
|---|---|---|---|
| PATCH | `/users/me` | self | display name |
| POST | `/users/me/password` | self | `{current_password, new_password}`; revokes other sessions |
| GET | `/workspaces` | self | workspaces you belong to |
| POST | `/workspaces` | self | `{name}` → you become owner |
| GET / PATCH | `/workspaces/{ws}` | V / A | settings: limits, retention, budgets |
| GET | `/workspaces/{ws}/members` | V | |
| POST | `/workspaces/{ws}/members` | A | `{email, role}`; the user must already exist (no email sending in the MVP) |
| PATCH / DELETE | `/workspaces/{ws}/members/{user_id}` | A (O to change owners) | |
| GET | `/workspaces/{ws}/stats` | V | dashboard counts and recent activity |
| GET | `/workspaces/{ws}/audit-logs` | A | filters: `action`, `actor`, `resource_type`, `from`, `to` |

### 3.4 Projects

| Method | Path | Role |
|---|---|---|
| GET / POST | `/workspaces/{ws}/projects` | V / M |
| GET / PATCH / DELETE | `/projects/{project_id}` | V / M / A |

### 3.5 Datasets

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/projects/{p}/datasets` | V | |
| POST | `/projects/{p}/datasets` | M | **Body = the raw file** (`Content-Type: text/csv`), `?name=&description=`, header `X-Filename` (URL-encoded, display only), optional `Idempotency-Key` → `202 {dataset, version}` (ADR-023) |
| POST | `/projects/{p}/datasets/benchmarks` | M | `{benchmark: "uci_bank_marketing" \| "uci_wine_quality"}` → `202` |
| GET / PATCH / DELETE | `/datasets/{d}` | V / M / A | DELETE is a soft delete and schedules purge after retention |
| GET | `/datasets/{d}/versions` | V | |
| POST | `/datasets/{d}/versions` | M | upload a new version (raw body, as above) → `202` |
| GET | `/dataset-versions/{v}` | V | status, sha256, size, rows, columns, schema |
| GET | `/dataset-versions/{v}/preview` | V | `?limit≤100&offset` → `{columns, rows}`. Values truncated to 200 chars. |
| GET | `/dataset-versions/{v}/profile` | V | `DatasetProfile` incl. quality score breakdown |
| POST | `/dataset-versions/{v}/profile` | M | re-profile with a newer engine → `202` |
| GET | `/dataset-versions/{v}/findings` | V | data-level reliability findings |
| GET | `/dataset-versions/{v}/download` | M | streams the original; `Content-Disposition` uses the sanitised filename |

**Upload limits (defaults):**

- size 200 MB
- 2,000,000 rows, 500 columns
- extensions `.csv`, `.tsv`, `.txt`
- encoding UTF-8 / UTF-8-BOM / Latin-1 (detected)
- content sniffed: no binary, no zip; formula-injection cells are escaped in previews and exports
- filename sanitised; path separators and control characters rejected

### 3.6 Experiment configuration (Experiment Studio)

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/registry/models?task=classification` | V | allowlisted models, parameter ranges, defaults, budget cost weights |
| GET | `/registry/metrics?task=regression` | V | allowlisted metrics and their direction |
| POST | `/experiment-configs/validate` | M | `{dataset_version_id, config}` → `{valid, errors, warnings, normalized_config, config_hash, cost_estimate}`. Dry run; nothing is stored. |
| GET | `/experiment-configs/{c}` | V | immutable config |

### 3.7 Experiments

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/projects/{p}/experiments` | V | filters: `status`, `workflow`, `dataset_id` |
| POST | `/projects/{p}/experiments` | M | `{dataset_version_id, config}` + `Idempotency-Key` → `202 Experiment` |
| GET | `/experiments/{e}` | V | status, progress, selection (incl. *why* the winner was chosen), metrics, environment, links |
| GET | `/experiments/{e}/models` | V | `ModelRun[]` leaderboard |
| GET | `/experiments/{e}/diagnostics` | V | confusion matrix, ROC/PR curves, residuals, feature importance, SHAP summary (precomputed, downsampled) |
| GET | `/experiments/{e}/events` | V | **SSE** ([§5](#5-server-sent-events)) |
| POST | `/experiments/{e}/cancel` | M | `202`; cooperative cancel at the next checkpoint, hard kill after 60 s |
| POST | `/experiments/{e}/rerun` | M | `202` new experiment with the same `config_id` and `dataset_version_id`; a reproducibility check is created when it finishes |
| POST | `/experiments/{e}/clone` | M | returns the config for editing in the Studio (no run) |
| GET | `/experiments/{e}/reproducibility` | V | `ReproducibilityCheck[]` |
| GET | `/experiments/{e}/findings` | V | |
| GET | `/experiments/{e}/artifacts/{kind}` | M | `kind ∈ model \| predictions \| metadata`; streamed; `model` is a joblib file plus a manifest |
| PATCH | `/findings/{f}` | M | `{status, resolution_note}`; `dismissed` requires a note; audited |

### 3.8 Agent

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/projects/{p}/agent-runs` | M | `{dataset_version_id, objective, target?, task?, budget?}` + `Idempotency-Key` → `202 AgentRun` |
| GET | `/projects/{p}/agent-runs` | V | |
| GET | `/agent-runs/{r}` | V | state, status, current plan summary, experiment link |
| GET | `/agent-runs/{r}/steps` | V | timeline: each state, attempts, explanations, tool calls |
| GET | `/agent-runs/{r}/plan` | V | latest `ExperimentPlan` + `plan_version`, `plan_hash`, cost estimate, rationale |
| GET | `/agent-runs/{r}/plans` | V | all versions |
| POST | `/agent-runs/{r}/decision` | M | `Decision` (below). Only valid in `HUMAN_APPROVAL`, otherwise `409 invalid_state_transition` |
| POST | `/agent-runs/{r}/retry` | M | from `FAILED`: resume from the last successful checkpoint |
| POST | `/agent-runs/{r}/cancel` | M | |
| GET | `/agent-runs/{r}/events` | V | **SSE** |

```json
POST /api/v1/agent-runs/{r}/decision
{
  "decision": "approved | rejected | modified | retry",
  "plan_version": 1,
  "plan_hash": "9f2c…",
  "modifications": {                      // only with "modified"; validated PlanModification
    "primary_metric": "recall",
    "models": {"remove": ["decision_tree"]},
    "exclude_columns": ["duration"],
    "budget": {"max_wall_minutes": 10}
  },
  "comment": "Drop duration: it is only known after the call."
}
```

- `modified` makes the agent produce plan version n+1, which must be approved again.
- `retry` regenerates the plan, for example after the user fixed the data.
- `rejected` ends the run in `COMPLETED` with outcome `rejected_by_user`.

### 3.9 Comparisons (agent vs conventional)

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/projects/{p}/comparisons` | M | `{dataset_version_id, target, split_seed, metrics, budget}` → `202`; runs both arms with matched settings |
| GET | `/comparisons/{c}` | V | both experiments, `matched_on`, results table |
| GET | `/projects/{p}/comparisons` | V | |

### 3.10 Reports

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/experiments/{e}/reports`, `/comparisons/{c}/reports` | M | `{format: markdown \| html \| pdf}` → `202 Report` |
| GET | `/reports/{id}` | V | |
| GET | `/reports/{id}/download` | V | |

---

## 4. Core response models (abridged)

```jsonc
// Experiment
{
  "id": "0193…", "project_id": "…", "dataset_version_id": "…", "config_id": "…",
  "workflow": "agent", "agent_run_id": "…", "rerun_of": null,
  "status": "running", "progress": 0.42,
  "seed": 42, "config_hash": "ab12…", "dataset_sha256": "77c0…",
  "best_model_key": null, "selection": null, "test_metrics": null,
  "mlflow_run_id": "…",            // ID only; the MLflow UI link is built by the web app from config
  "environment": {"python": "3.12.12", "packages": {"scikit-learn": "1.9.1"}, "cpu": "arm64", "code_commit": "1a2b3c4"},
  "queued_at": "…", "started_at": "…", "finished_at": null, "duration_ms": null,
  "error": null, "version": 3
}

// selection (set when succeeded)
{
  "primary_metric": "f1", "direction": "maximize", "basis": "cv_mean_on_training_data",
  "winner": "random_forest+threshold",
  "reason": "Highest mean CV F1 (0.652 ± 0.011); 0.009 ahead of LightGBM, larger than 1 SD of the difference across folds.",
  "runner_up": {"model_key": "lightgbm", "cv_mean": 0.643},
  "test_used_for_selection": false
}

// ReliabilityFinding
{
  "id": "…", "code": "LEAK_TARGET_PROXY", "kind": "detection", "category": "target_leakage",
  "severity": "critical", "detection_method": "single-feature 5-fold CV ROC-AUC with a depth-limited tree",
  "evidence": {"column": "leak_copy", "roc_auc": 1.0, "threshold": 0.97},
  "explanation": "This column alone predicts the target almost perfectly.",
  "recommendation": "Confirm it is known before the outcome; otherwise exclude it and re-run.",
  "status": "open"
}
```

---

## 5. Server-Sent Events

`GET /api/v1/experiments/{e}/events` (also `/agent-runs/{r}/events`, `/dataset-versions/{v}/events`)

- Auth by cookie and checked like any GET. `Last-Event-ID` resumes from PostgreSQL `run_events`.
- Heartbeat comment every 15 s. The server closes after a terminal event.

```
id: 57
event: model_finished
data: {"seq":57,"ts":"2026-11-07T12:03:11Z","model_key":"lightgbm","cv_mean":0.643,"cv_std":0.012,"elapsed_s":38.2}
```

| Event | Payload |
|---|---|
| `state_changed` | `{from, to}` (agent) or `{status}` (experiment) |
| `step_started` / `step_finished` | `{state, attempt, explanation?}` |
| `tool_called` | `{tool, status, duration_ms}` (inputs not streamed) |
| `progress` | `{fraction, message}` |
| `model_started` / `model_finished` | `{model_key, …metrics}` |
| `warning` | `{finding_id, severity, code}` |
| `log` | `{level, message}` (allowlisted engine messages only) |
| `awaiting_approval` | `{plan_id, plan_version}` |
| `completed` / `failed` / `cancelled` | `{summary}` / `{error_code, message}` |

---

## 6. ExperimentConfig v1

The contract between the UI, the agent and the engine. Stored immutably in `experiment_configs` with
`schema_version = "experiment-config/v1"`. Unknown fields are **rejected** (`extra="forbid"`).

```jsonc
{
  "schema_version": "experiment-config/v1",
  "target": {"column": "y", "task": "classification", "positive_label": "yes"},
  "features": {
    "exclude": ["duration"],                       // user / agent exclusions, each with a reason in the plan
    "categorical": ["SeniorCitizen"],              // type overrides
    "numeric": [],
    "datetime_expand": true,
    "time_column": null                            // set → temporal split + temporal-leakage checks
  },
  "preprocessing": {
    "numeric_imputation": "auto",                  // auto|mean|median|knn|mice|model
    "categorical_imputation": "auto",              // auto|mode|missing_category
    "imputation_overrides": {"TotalCharges": "model"},
    "scaling": "standard",                         // standard|robust|none
    "encoding": {"kind": "onehot", "max_categories": 30},
    "imbalance": "auto"                            // auto|smote|class_weight|none
  },
  "models": [
    {"key": "logistic_regression", "search": "default"},
    {"key": "random_forest", "params": {"n_estimators": 300}, "search": "default"},
    {"key": "xgboost", "search": "default"}
  ],                                               // keys must exist in the registry for this task; baseline is always added
  "ensemble": {"enabled": true, "top_k": 3},
  "evaluation": {
    "split": {"strategy": "stratified", "test_size": 0.2, "seed": 42},   // stratified|random|group|temporal
    "group_column": null,
    "cv": {"folds": 5, "repeats": 3},
    "primary_metric": "f1",                        // or a custom objective below
    "custom_objective": null,                      // {"kind":"fbeta","beta":2} | {"kind":"recall_at_precision","min_precision":0.5}
    "metrics": ["accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc"],
    "threshold_tuning": true
  },
  "search": {"strategy": "random", "n_iter": 15, "cv_folds": 3, "max_rows": 10000},
  "budget": {"max_fits": 1500, "max_wall_minutes": 20, "max_memory_mb": 2500, "n_jobs": 4},
  "explainability": {"feature_importance": true, "shap": {"enabled": true, "max_rows": 1000}},
  "seed": 42,
  "max_rows": 50000
}
```

**Server-side validation** (beyond types):

- the target exists, is not excluded, and suits the task
- there is no column overlap between `exclude`, `categorical` and `numeric`
- model keys and parameters are inside the registry ranges
- the metric suits the task
- `group_column` and `time_column` exist
- `folds` is at most the smallest class count
- the cost estimate fits the budget and the workspace limits

Defaults are filled in by the server and returned as `normalized_config`, so the stored config is always complete
and the hash is stable.
