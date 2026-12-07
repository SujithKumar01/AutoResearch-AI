# Database schema

Status: migrations **0001** (users, workspaces, members, audit log) and **0002** (auth sessions, identities, projects, datasets, versions, profiles, outbox, idempotency keys) are implemented. The remaining tables arrive with their phases. Implemented with SQLAlchemy 2.1 models and Alembic.

- PostgreSQL 18. One cluster with three logical stores:
  - database `autoresearch`, schema `app`: everything below
  - database `autoresearch`, schema `langgraph`: tables owned by `langgraph-checkpoint-postgres` (agent checkpoints)
  - database `mlflow`: owned by the MLflow server
- Primary keys are **UUIDv7** (`uuidv7()`, native in PostgreSQL 18). They are time-ordered, so indexes stay compact,
  and they are not guessable like serial integers. `run_events` and `audit_logs` use `bigint identity` for strict ordering.
- All timestamps are `timestamptz` in UTC.
- Every tenant-owned table has a **`workspace_id`**, even when the parent row already implies it. Every repository query
  filters on it, and Phase 8 can add PostgreSQL Row-Level Security policies on the same column.
- JSON payloads use `jsonb`. Each payload has a Pydantic model and a `schema_version` where it is a public contract.
- Soft delete (`deleted_at`) for user-facing resources. A retention job hard-deletes rows and S3 objects after the
  retention period.

---

## 1. Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ user_identities : has
    users ||--o{ auth_sessions : has
    users ||--o{ workspace_members : "is member"
    workspaces ||--o{ workspace_members : has
    workspaces ||--o{ projects : owns
    projects ||--o{ datasets : contains
    datasets ||--o{ dataset_versions : "versioned as"
    dataset_versions ||--o| dataset_profiles : "profiled by"
    dataset_versions ||--o{ experiments : "used by"
    workspaces ||--o{ experiment_configs : owns
    experiment_configs ||--o{ experiments : "executed as"
    projects ||--o{ agent_runs : contains
    agent_runs ||--o{ agent_steps : records
    agent_steps ||--o{ tool_calls : makes
    agent_runs ||--o{ experiment_plans : proposes
    experiment_plans ||--o{ approvals : "decided by"
    agent_runs ||--o{ experiments : launches
    experiments ||--o{ model_runs : trains
    experiments ||--o| experiments : "rerun of"
    experiments ||--o{ reliability_findings : raises
    dataset_versions ||--o{ reliability_findings : raises
    experiments ||--o{ reproducibility_checks : "checked by"
    experiments ||--o{ comparisons : "compared in"
    experiments ||--o{ reports : documents
    artifacts ||--o| reports : stores
    workspaces ||--o{ artifacts : owns
    workspaces ||--o{ audit_logs : records
    experiments ||--o{ run_events : streams
```

---

## 2. Tables

Notation: **PK** primary key, **FK** foreign key, **U** unique, **IX** index, `?` nullable.

### 2.1 Identity and tenancy

**`users`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | `uuidv7()` |
| email | citext U | normalised, lower-case |
| password_hash | text? | Argon2id PHC string; null for OIDC-only users |
| display_name | text | |
| is_active | bool | default true |
| email_verified_at | timestamptz? | |
| failed_login_count | int | for lockout / backoff |
| locked_until | timestamptz? | |
| last_login_at | timestamptz? | |
| created_at, updated_at | timestamptz | |

**`user_identities`** (OIDC-ready; unused until an IdP is configured)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users | ON DELETE CASCADE |
| provider | text | e.g. `google`, `github`, `oidc:<issuer>` |
| subject | text | IdP `sub` |
| created_at | timestamptz | |
| | | **U** (provider, subject) |

**`auth_sessions`** (refresh-token families)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid FK users | |
| family_id | uuid | rotation family; reuse of an old token revokes the family |
| token_hash | bytea U | SHA-256 of the opaque refresh token (the token itself is never stored) |
| expires_at | timestamptz | |
| revoked_at | timestamptz? | |
| replaced_by | uuid? | next token in the family |
| user_agent | text? | truncated |
| ip_hash | bytea? | salted hash, not the raw IP |
| created_at | timestamptz | **IX** (user_id, revoked_at) |

**`workspaces`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| name | text | |
| slug | citext U | URL-safe |
| created_by | uuid FK users | |
| settings | jsonb | limits overrides, retention days, default budgets |
| created_at, updated_at, deleted_at? | timestamptz | |

**`workspace_members`**

| Column | Type | Notes |
|---|---|---|
| workspace_id | uuid FK workspaces | **PK** (workspace_id, user_id) |
| user_id | uuid FK users | **IX** user_id |
| role | enum `workspace_role` | `owner` \| `admin` \| `member` \| `viewer` |
| created_at | timestamptz | |

Every user gets a personal workspace at registration. A constraint trigger guarantees each workspace keeps at least
one `owner`.

### 2.2 Projects and datasets

**`projects`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK workspaces | **IX** |
| name | text | **U** (workspace_id, name) where deleted_at is null |
| description | text? | |
| created_by | uuid FK users | |
| archived_at, deleted_at | timestamptz? | |
| created_at, updated_at | timestamptz | |

**`datasets`** (a logical dataset; content lives in versions)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | **IX** |
| project_id | uuid FK projects | **IX** |
| name | text | **U** (project_id, name) where deleted_at is null |
| description | text? | |
| source | enum `dataset_source` | `upload` \| `benchmark` |
| benchmark_key | text? | `uci_bank_marketing`, `uci_wine_quality` |
| latest_version | int | |
| retention_days | int? | overrides workspace default |
| created_by | uuid FK users | |
| created_at, updated_at, deleted_at? | timestamptz | |

**`dataset_versions`** (**immutable** after `status = ready`)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | **IX** (workspace_id, sha256) for de-duplication |
| dataset_id | uuid FK datasets | |
| version | int | **U** (dataset_id, version) |
| sha256 | char(64) | of the exact uploaded bytes |
| storage_key | text | opaque S3 key; **never returned by the API** |
| original_filename | text | sanitised, display only |
| size_bytes | bigint | |
| content_type | text | detected, not trusted from the client |
| encoding, delimiter | text | detected |
| n_rows, n_columns | int? | set after validation |
| schema | jsonb | `[{name, inferred_type, nullable, ...}]`, schema_version |
| status | enum `version_status` | `uploaded` → `validating` → `ready` \| `rejected` |
| rejection | jsonb? | `{code, detail}` |
| created_by | uuid FK users | |
| created_at | timestamptz | |

**`dataset_profiles`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| dataset_version_id | uuid FK | **U** (dataset_version_id, profiler_version) |
| profiler_version | text | engine version that produced it |
| profile | jsonb | per-column stats, type repairs with reasons, missing, duplicates, outliers, cardinality, target candidates |
| quality_score | numeric(5,2) | 0–100 |
| quality_breakdown | jsonb | each rule, its deduction and evidence ([SYSTEM_DESIGN §2.3](SYSTEM_DESIGN.md#23-data-quality-score)) |
| created_at | timestamptz | |

### 2.3 Experiments

**`experiment_configs`** (**immutable**, content-addressed)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| schema_version | text | e.g. `experiment-config/v1` |
| config | jsonb | validated `ExperimentConfigV1` ([API_DOCUMENTATION §6](API_DOCUMENTATION.md#6-experimentconfig-v1)) |
| config_hash | char(64) | SHA-256 of canonical JSON (sorted keys, no whitespace); **U** (workspace_id, config_hash) |
| created_by | uuid FK users | |
| created_at | timestamptz | |

A `BEFORE UPDATE` trigger rejects any update. A changed configuration is a new row.

**`experiments`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, project_id | uuid FK | **IX** (project_id, created_at desc) |
| dataset_version_id | uuid FK | must be `ready` |
| config_id | uuid FK experiment_configs | |
| workflow | enum `workflow_kind` | `agent` \| `studio` (manual config) \| `conventional` |
| agent_run_id | uuid? FK agent_runs | |
| rerun_of | uuid? FK experiments | |
| comparison_id | uuid? FK comparisons | |
| status | enum `job_status` | `queued` \| `running` \| `succeeded` \| `failed` \| `cancelled` \| `timed_out` |
| progress | real | 0–1 (latest; history lives in run_events) |
| idempotency_key | text? | **U** (workspace_id, idempotency_key) |
| celery_task_id | text? | |
| mlflow_experiment_id, mlflow_run_id | text? | |
| seed | int | copied from config for querying |
| best_model_key | text? | |
| selection | jsonb? | metric, direction, CV scores, **why** the winner was chosen |
| test_metrics | jsonb? | winner's held-out metrics |
| environment | jsonb | python, packages, OS, CPU, RAM, image digest |
| code_commit | text | git SHA baked into the image at build time |
| error | jsonb? | `{code, message, retryable}`; no stack traces to clients |
| queued_at, started_at?, finished_at? | timestamptz | |
| duration_ms | bigint? | |
| created_by | uuid FK users | |

**`model_runs`** (one per candidate model inside an experiment)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, experiment_id | uuid FK | **IX** experiment_id |
| model_key | text | registry key, e.g. `random_forest` |
| params | jsonb | final parameters after tuning |
| search | jsonb? | search space, budget, best CV score |
| cv_metrics | jsonb | mean and std per metric |
| test_metrics | jsonb | |
| train_metrics | jsonb | for overfitting checks |
| repeat_metrics | jsonb | per extra split |
| fit_seconds | real | |
| is_best | bool | |
| mlflow_run_id | text? | nested run |
| model_artifact_id | uuid? FK artifacts | |
| status | enum `job_status` | a single model may fail without failing the experiment |

**`run_events`** (durable progress stream; SSE replays from here)

| Column | Type | Notes |
|---|---|---|
| id | bigint identity PK | |
| workspace_id | uuid | |
| subject_type | enum | `experiment` \| `agent_run` \| `dataset_version` \| `report` |
| subject_id | uuid | **IX** (subject_type, subject_id, seq) |
| seq | int | per subject, gap-free |
| type | text | `state_changed`, `progress`, `model_started`, `warning`, … |
| payload | jsonb | |
| created_at | timestamptz | partition by month if it grows |

### 2.4 Agent

**`agent_runs`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | also the LangGraph `thread_id` |
| workspace_id, project_id | uuid FK | |
| dataset_version_id | uuid FK | |
| objective_text | text | user's natural-language request (max 4,000 chars) |
| objective | jsonb? | parsed `ObjectiveSpec` |
| state | enum `agent_state` | the 14 states of [AGENT_DESIGN §2](AGENT_DESIGN.md#2-state-machine) + `CANCELLED` |
| status | enum | `running` \| `awaiting_approval` \| `waiting_on_job` \| `completed` \| `failed` \| `cancelled` |
| llm_provider, llm_model | text? | null = rule-based |
| graph_version | text | graph definition version, for resuming safely |
| current_plan_id | uuid? FK experiment_plans | |
| error | jsonb? | |
| created_by | uuid FK users | |
| created_at, updated_at, completed_at? | timestamptz | |

**`agent_steps`**: one row per state execution attempt.

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, agent_run_id | uuid FK | **U** (agent_run_id, seq) |
| seq | int | |
| state | enum agent_state | |
| attempt | int | retries increment this |
| status | enum | `running` \| `succeeded` \| `failed` \| `skipped` |
| input, output | jsonb | validated state slices (no raw data rows) |
| explanation | text? | human-readable reasoning shown in the timeline |
| error | jsonb? | |
| started_at, finished_at? | timestamptz | |

**`tool_calls`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, agent_run_id, agent_step_id | uuid FK | |
| tool_name, tool_version | text | must exist in the registry |
| caller | enum | `graph` \| `llm` (LLM may call read-only tools only) |
| input, output | jsonb | |
| status | enum | `succeeded` \| `failed` \| `rejected` (validation) |
| duration_ms | int | |
| created_at | timestamptz | |

**`experiment_plans`** (**immutable**; a modification creates version n+1)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, agent_run_id | uuid FK | **U** (agent_run_id, version) |
| version | int | |
| plan | jsonb | `ExperimentPlan` ([AGENT_DESIGN §4.5](AGENT_DESIGN.md#45-experimentplan)) |
| plan_hash | char(64) | approval must quote this hash |
| config_id | uuid FK experiment_configs | the exact config that will run |
| estimated_cost | jsonb | fits, CPU-seconds, wall-time range, memory |
| rationale | jsonb | per decision: what, why, evidence, source (`rule` / `llm`) |
| created_at | timestamptz | |

**`approvals`** (append-only)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, agent_run_id, plan_id | uuid FK | |
| decision | enum | `approved` \| `rejected` \| `modified` \| `retry` |
| plan_hash | char(64) | must equal the plan's hash |
| modifications | jsonb? | validated `PlanModification` |
| comment | text? | |
| decided_by | uuid FK users | role ≥ member |
| decided_at | timestamptz | |

### 2.5 Reliability, reproducibility, comparison

**`reliability_findings`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| dataset_version_id | uuid? FK | for data-level findings |
| experiment_id | uuid? FK | for run-level findings; one of the two is required |
| code | text | stable, e.g. `LEAK_TARGET_PROXY`, `SPLIT_DUPLICATE_ROWS` |
| kind | enum | `prevention` (a guard that acted) \| `detection` \| `warning` \| `manual_review` |
| category | enum | `target_leakage`, `preprocessing_leakage`, `duplicate_overlap`, `identifier`, `post_outcome`, `temporal`, `cv_protocol`, `test_contamination`, `feature_selection`, `suspicious_performance`, `target_handling`, `data_quality`, `evaluation`, `reproducibility` |
| severity | enum | `critical` \| `high` \| `medium` \| `low` \| `info` |
| detection_method | text | e.g. `single-feature CV AUC (DecisionTree, 5-fold)` |
| evidence | jsonb | numbers, columns, thresholds; never raw rows |
| explanation | text | |
| recommendation | text | |
| status | enum | `open` \| `acknowledged` \| `resolved` \| `dismissed` |
| resolved_by | uuid? FK users | |
| resolution_note | text? | required when dismissed |
| created_at, updated_at | timestamptz | **IX** (workspace_id, status, severity) |

**`reproducibility_checks`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| original_experiment_id, rerun_experiment_id | uuid FK | **U** pair |
| classification | enum | `exact` \| `within_tolerance` \| `different` \| `inconclusive` |
| tolerance | jsonb | `{abs, rel}` used |
| metric_diffs | jsonb | per model and metric: original, rerun, delta |
| prediction_match | jsonb | hash equality, share of identical predictions |
| environment_diff | jsonb | changed packages, python, CPU arch, code commit |
| reasons | jsonb | why this classification |
| created_at | timestamptz | |

**`comparisons`** (agent vs conventional)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id, project_id | uuid FK | |
| dataset_version_id | uuid FK | same for both arms |
| matched_on | jsonb | target, split seed, split strategy, metrics, budget, evaluation boundary |
| agent_experiment_id, conventional_experiment_id | uuid FK experiments | |
| status | enum job_status | |
| results | jsonb | performance, runtime, experiment count, reproducibility, leakage findings, effort, report completeness |
| created_by | uuid FK users | |
| created_at | timestamptz | |

### 2.6 Artifacts, reports, audit

**`artifacts`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| kind | enum | `dataset_original`, `model`, `predictions`, `report`, `plot`, `profile`, `other` |
| owner_type, owner_id | text, uuid | polymorphic owner (experiment, model_run, report, dataset_version) |
| storage_key | text | opaque; never returned |
| content_type | text | |
| size_bytes | bigint | |
| sha256 | char(64) | verified on download |
| created_at, deleted_at? | timestamptz | |

**`reports`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | |
| subject_type, subject_id | text, uuid | experiment or comparison |
| format | enum | `markdown` \| `html` \| `pdf` |
| status | enum job_status | |
| artifact_id | uuid? FK artifacts | |
| generator_version | text | |
| created_by | uuid FK users | |
| created_at | timestamptz | |

**`audit_logs`** (append-only; the app role has `INSERT, SELECT` only)

| Column | Type | Notes |
|---|---|---|
| id | bigint identity PK | |
| workspace_id | uuid? | null for account-level events |
| actor_user_id | uuid? | null for system |
| action | text | `dataset.upload`, `plan.approve`, `member.role_change`, `auth.login_failed`, … |
| resource_type, resource_id | text, uuid? | |
| outcome | enum | `success` \| `denied` \| `error` |
| request_id | text | correlates with logs and traces |
| ip_hash | bytea? | |
| user_agent | text? | |
| metadata | jsonb | before/after for changes, no secrets |
| created_at | timestamptz | **IX** (workspace_id, created_at desc) |

**`idempotency_keys`** (added in Phase 2)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| workspace_id | uuid FK | **U** (workspace_id, key) |
| key | text | client-supplied `Idempotency-Key` |
| request_hash | text | SHA-256 of the request (including the file hash); a different request with the same key → 409 |
| status_code, response | int, jsonb | replayed verbatim on a retry |
| created_at | timestamptz | |

**`dataset_profiles.preview`** (added in Phase 2): the first 50 rows as uploaded, truncated to 200 characters per cell
and formula-escaped, so the API never needs to parse files.

**`outbox`** (transactional outbox for reliable job dispatch, SYSTEM_DESIGN §5)

| Column | Type | Notes |
|---|---|---|
| id | bigint identity PK | |
| topic | text | Celery task name |
| payload | jsonb | IDs only |
| created_at | timestamptz | |
| dispatched_at | timestamptz? | **IX** where dispatched_at is null |
| attempts | int | |

---

## 3. Enumerations

| Enum | Values |
|---|---|
| `workspace_role` | owner, admin, member, viewer |
| `version_status` | uploaded, validating, ready, rejected |
| `job_status` | queued, running, succeeded, failed, cancelled, timed_out |
| `workflow_kind` | agent, studio, conventional |
| `agent_state` | INITIALIZATION, DATASET_ANALYSIS, DATA_VALIDATION, TASK_UNDERSTANDING, EXPERIMENT_PLANNING, HUMAN_APPROVAL, PREPROCESSING, MODEL_SELECTION, EXPERIMENT_EXECUTION, EVALUATION, RELIABILITY_VALIDATION, REPORT_GENERATION, COMPLETED, FAILED, CANCELLED |
| `finding_severity` | critical, high, medium, low, info |
| `finding_kind` | prevention, detection, warning, manual_review |
| `finding_status` | open, acknowledged, resolved, dismissed |
| `repro_class` | exact, within_tolerance, different, inconclusive |

Enums are PostgreSQL enum types created by migrations. Adding a value requires a migration, which is intentional
because these values appear in API contracts.

---

## 4. Integrity rules enforced in the database

1. `experiment_configs` and `experiment_plans` cannot be updated (trigger).
2. `dataset_versions` cannot change `sha256`, `storage_key`, `version` or `dataset_id` after insert (trigger).
3. `experiments.dataset_version_id` must belong to the same `workspace_id` (composite FK
   `(dataset_version_id, workspace_id)` → `dataset_versions(id, workspace_id)`; the same pattern applies to every
   cross-table reference). This makes cross-tenant links impossible even with a bug in the service layer.
4. `approvals.plan_hash` must equal the referenced plan's `plan_hash` (trigger).
5. `audit_logs`: no UPDATE or DELETE grants for the application role.
6. Each workspace has at least one owner (constraint trigger).

---

## 5. Migrations and roles

- Alembic in `packages/core/migrations`. Autogenerate is allowed as a draft and every migration is reviewed by hand.
  Down-migrations are written for every change except data-destroying ones, which are marked irreversible.
- `alembic upgrade head` runs as a one-off container (`migrate`) before `api` and workers start. Application
  processes never run DDL.
- Database roles:
  - `autoresearch_owner`: migrations only
  - `autoresearch_app`: DML only; `audit_logs` is insert/select only
  - `autoresearch_readonly`: analytics and research queries
  - `mlflow`: its own database only
- CI runs `alembic upgrade head` → `alembic downgrade base` → `upgrade head` against a fresh PostgreSQL 18.
