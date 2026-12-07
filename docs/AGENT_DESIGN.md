# Agent design

Status: **Phase 0 draft for review.** Implemented in `packages/agent` in Phase 5 with LangGraph 1.2 and
`langgraph-checkpoint-postgres` 3.2.

## 1. Principles

1. **The graph decides the order of work; the LLM never does.** States and transitions are fixed in code. An LLM,
   if configured, may only *fill in* typed fields (parse the objective, suggest plan adjustments, write
   explanations) and call **read-only** tools.
2. **Every number comes from a tool, not from the LLM.** Metrics, scores, row counts and findings are produced by
   deterministic engine code. LLM text that cites numbers is checked against tool outputs, and unverifiable claims
   are removed.
3. **No generated code runs, ever.** Tools are Python functions in an allowlisted registry, called with
   Pydantic-validated arguments. There is no `exec`, no `eval`, no shell and no dynamic import.
4. **Approval cannot be bypassed.** Execution needs an `approved` decision whose `plan_hash` equals the hash of the
   plan being run. This is checked in the graph node, again inside the `experiment_executor` tool, and again in the
   API (defence in depth).
5. **Works without an LLM.** `RuleBasedProvider` is the default and the test baseline. An LLM adds convenience and
   explanation, never correctness.
6. **Durable and resumable.** State is checkpointed to PostgreSQL after every node. Waiting for a human or for an ML
   job is a LangGraph `interrupt()`, not a blocked worker.

## 2. State machine

```mermaid
stateDiagram-v2
    [*] --> INITIALIZATION
    INITIALIZATION --> DATASET_ANALYSIS
    DATASET_ANALYSIS --> DATA_VALIDATION
    DATA_VALIDATION --> TASK_UNDERSTANDING: valid / warnings only
    DATA_VALIDATION --> FAILED: blocking issue (e.g. target missing, 1 class)
    TASK_UNDERSTANDING --> EXPERIMENT_PLANNING
    TASK_UNDERSTANDING --> HUMAN_APPROVAL: target or task unclear
    EXPERIMENT_PLANNING --> HUMAN_APPROVAL
    HUMAN_APPROVAL --> PREPROCESSING: approved (hash matches)
    HUMAN_APPROVAL --> EXPERIMENT_PLANNING: modified / retry
    HUMAN_APPROVAL --> COMPLETED: rejected
    PREPROCESSING --> MODEL_SELECTION
    MODEL_SELECTION --> EXPERIMENT_EXECUTION
    EXPERIMENT_EXECUTION --> EVALUATION: job succeeded
    EXPERIMENT_EXECUTION --> FAILED: job failed / timed out
    EVALUATION --> RELIABILITY_VALIDATION
    RELIABILITY_VALIDATION --> REPORT_GENERATION
    REPORT_GENERATION --> COMPLETED
    COMPLETED --> [*]
    FAILED --> [*]

    note right of HUMAN_APPROVAL
        interrupt(): checkpoint saved,
        status = awaiting_approval
    end note
    note right of EXPERIMENT_EXECUTION
        interrupt(): waits for worker-ml
        status = waiting_on_job
    end note
```

`CANCELLED` (not drawn) can be reached from any non-terminal state through `/cancel`. `FAILED` keeps its checkpoint, so
`/retry` resumes from the last successful node.

Reliability problems do **not** move the run to `FAILED`. A critical leakage finding is still a completed experiment,
reported prominently. The user sees the result and the reason not to trust it.

## 3. Shared agent state

LangGraph state is a Pydantic model. Each node reads the fields it needs and returns a partial update, validated
before it is merged. Large data (rows, models) never enters the state; only IDs and summaries do.

```python
class AgentState(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)

    # identity (set at INITIALIZATION, never changed)
    run_id: UUID
    workspace_id: UUID
    project_id: UUID
    user_id: UUID
    dataset_version_id: UUID
    graph_version: str                       # e.g. "agent-graph/1.0"
    request_id: str

    # progress
    state: AgentStateName
    attempt: int = 0
    history: list[StepRecord] = []          # (state, status, started, finished, explanation)

    # products of each stage (None until produced)
    objective: ObjectiveSpec | None = None
    dataset_summary: DatasetSummary | None = None
    validation: ValidationReport | None = None
    task: TaskSpec | None = None
    plan: ExperimentPlan | None = None
    approval: ApprovalDecision | None = None
    preprocessing: PreprocessingPlan | None = None
    model_selection: ModelSelection | None = None
    experiment_id: UUID | None = None
    evaluation: EvaluationSummary | None = None
    reliability: ReliabilitySummary | None = None
    report_id: UUID | None = None

    # control
    outcome: Literal["success", "rejected_by_user", "failed", "cancelled"] | None = None
    errors: list[AgentError] = []
    budget: Budget
```

## 4. Per-state contracts

Each node: **input** (state fields required) → **tools** → **output** (state fields written) → **validation** →
**errors / retry**.

| # | State | Requires | Tools | Writes | Validation | Retry |
|---|---|---|---|---|---|---|
| 1 | INITIALIZATION | ids, objective text | — | `budget`, `history` | version is `ready`; user has `member` role; objective ≤ 4,000 chars | none |
| 2 | DATASET_ANALYSIS | dataset_version_id | `dataset_profile`, `feature_analysis` | `dataset_summary` | profile exists for current engine version (else compute) | infra errors: 3× exp. backoff |
| 3 | DATA_VALIDATION | dataset_summary | `dataset_validate`, `leakage_scan` (data-level) | `validation` | blocking rules → FAILED with reasons | infra only |
| 4 | TASK_UNDERSTANDING | objective text, summary | `task_classifier`; LLM `parse_objective` (optional) | `objective`, `task` | target exists; task compatible with target; conflicts recorded | LLM: 2×, then rule parser |
| 5 | EXPERIMENT_PLANNING | task, validation | `preprocessing_planner`, `model_recommender`, `experiment_planner` | `plan` (+ stored `experiment_plans` row, config, cost) | plan → `ExperimentConfigV1` validates; cost ≤ budget | LLM suggestions: 2×, then rules only |
| 6 | HUMAN_APPROVAL | plan | — (`interrupt`) | `approval` | decision for current `plan_version` and `plan_hash` | n/a |
| 7 | PREPROCESSING | approved plan | `dataset_version` (resolve working copy), `preprocessing_planner` (freeze) | `preprocessing` | frozen plan equals approved plan section | infra only |
| 8 | MODEL_SELECTION | approved plan | `model_recommender` (freeze) | `model_selection` | all keys in registry; same as approved | none |
| 9 | EXPERIMENT_EXECUTION | approval, config_id | `experiment_executor` (enqueue, then `interrupt`) | `experiment_id` | approval guard; idempotency key = `run_id:plan_hash` | job-level: per Celery policy |
| 10 | EVALUATION | experiment_id | `model_evaluator`, `model_comparator` | `evaluation` | experiment `succeeded`; winner chosen on CV, never test | none |
| 11 | RELIABILITY_VALIDATION | experiment_id | `leakage_scan` (run-level results), `reproducibility_checker` (same-seed refit) | `reliability` | findings persisted with severity and evidence | infra only |
| 12 | REPORT_GENERATION | everything | `report_generator`; LLM `explain_results` (optional, checked) | `report_id` | every number in the narrative matches tool output | LLM: 2×, then template |
| 13 | COMPLETED | — | — | `outcome` | — | — |
| 14 | FAILED | error | — | `outcome`, `errors` | — | user `/retry` |

**Error classes**

- `ValidationError`: bad input, never retried; surfaced to the user.
- `InfraError`: DB, Redis or S3 hiccup; retried with backoff.
- `LLMError`: timeout, refusal or bad JSON; retried, then falls back to rules.
- `JobFailed`: the ML job failed; no automatic retry, because it is usually deterministic.
- `GuardViolation`: e.g. approval hash mismatch; never retried; audited as a security event.

### 4.1 ObjectiveSpec

```python
class ObjectiveSpec(BaseModel):
    raw_text: str
    target: str | None                      # "customer subscription" → "y" via column-name matching
    task: Literal["classification", "regression"] | None
    priority_metric: MetricKey | None        # "prioritise recall" → recall
    constraints: list[MetricConstraint] = [] # "keep precision reasonable" → precision >= 0.5 (default, shown to user)
    excluded_columns: list[str] = []
    notes: list[str] = []                    # anything understood but not actionable
    source: Literal["rules", "llm"]
    confidence: Literal["high", "medium", "low"]
```

Example: *"Build a classification model to predict customer subscription. Prioritize recall while keeping precision
reasonable."* →
`task=classification, target="y" (matched: subscription ↔ y, the only binary column; confidence medium),
priority_metric=recall, constraints=[precision ≥ 0.50]`. This becomes the custom objective
`recall_at_precision(min_precision=0.5)`, and the user sees and can edit the 0.50 in the plan.

### 4.2 DatasetSummary

`{n_rows, n_columns, columns: [{name, kind, missing_pct, n_unique, repairs, role_hint}], duplicates_pct,
quality_score, target_candidates: [{column, task, reason}], sha256}`

### 4.3 ValidationReport

`{blocking: [Issue], warnings: [Issue], findings: [finding_id]}`. Blocking issues:

- the target is missing, or has a single class
- fewer than 50 usable rows
- every feature is excluded
- the file is unparseable

### 4.4 TaskSpec

`{target, task, positive_label?, n_classes?, imbalance: {minority_share, imbalanced}, mismatch: TaskMismatch?}`

A mismatch, for example the user says "regression" but the target has 2 values, sends the run to `HUMAN_APPROVAL`
with the question instead of guessing.

### 4.5 ExperimentPlan

```python
class PlanDecision(BaseModel):
    field: str                    # e.g. "preprocessing.imbalance"
    value: Any
    reason: str                   # plain language
    evidence: dict                # numbers from tools
    source: Literal["rule", "llm", "user"]

class ExperimentPlan(BaseModel):
    plan_version: int
    summary: str                                   # 3–5 sentences, for the approval screen
    config: ExperimentConfigV1                     # exactly what will run
    decisions: list[PlanDecision]                  # why each important choice was made
    risks: list[str]                               # e.g. "duration may be post-outcome (manual review)"
    manual_review: list[str]                       # findings the user must confirm
    cost: CostEstimate
    plan_hash: str                                 # sha256(canonical(config) + decisions)

class CostEstimate(BaseModel):
    total_fits: int                                # Σ models × (n_iter × search_folds + cv_folds × (1 + repeats)) + ensemble
    cpu_seconds: tuple[float, float]               # low/high from a calibration fit on a 2k-row sample
    wall_minutes: tuple[float, float]              # cpu_seconds / effective_parallelism
    peak_memory_mb: int
    within_budget: bool
```

### 4.6 ApprovalDecision

`{decision, plan_version, plan_hash, modifications: PlanModification?, comment?, decided_by, decided_at}`.
`PlanModification` can only touch these fields:

- primary metric and objective
- model add/remove (registry keys)
- excluded columns and type overrides
- imputation and imbalance options
- budget, seed, folds and test size

## 5. Tool registry

```python
@tool(name="leakage_scan", version="1.0", side_effects="none", llm_callable=True, timeout_s=120)
def leakage_scan(inp: LeakageScanInput, ctx: ToolContext) -> LeakageScanOutput: ...
```

The registry is built at import time from decorated functions. Unknown names are rejected. Inputs and outputs are
Pydantic models. Every call is recorded in `tool_calls` with timing, and `ToolContext` carries the tenant, the user and
the request ID, so tools can only reach data in the run's workspace.

| Tool | Wraps (engine) | Side effects | LLM may call | Output (summary) |
|---|---|---|---|---|
| `dataset_profile` | `profiling.profile_dataset` | writes profile (idempotent) | yes (read cached) | `DatasetSummary` |
| `dataset_validate` | rules on profile | none | yes | `ValidationReport` |
| `dataset_version` | resolve version → read-only working copy | none | no | `{version_id, sha256, local_path_token}` |
| `feature_analysis` | per-column stats, correlations, mutual information with target | none | yes | `FeatureAnalysis` |
| `leakage_scan` | `reliability.scan_single_feature_leakage` + ID/time/post-outcome heuristics | writes findings | yes | `LeakageScanOutput` |
| `task_classifier` | `profiling.detect_task` | none | yes | `TaskSpec` |
| `preprocessing_planner` | `preprocessing.plan_features` + imputation choices | none | yes | `PreprocessingPlan` |
| `model_recommender` | registry filtered by task, size and budget | none | yes | `ModelSelection` |
| `experiment_planner` | assemble + validate `ExperimentConfigV1`, cost estimate | writes config + plan | no | `ExperimentPlan` |
| `experiment_executor` | enqueue `engine.execute` | **enqueues ML job** | **no** | `{experiment_id}` |
| `model_evaluator` | read results, diagnostics | none | yes | `EvaluationSummary` |
| `model_comparator` | ranking, paired CV differences | none | yes | `Comparison` |
| `reproducibility_checker` | same-seed refit compare / rerun classification | may enqueue small job | no | `ReproducibilityResult` |
| `report_generator` | `reporting.build_report` | writes report artifact | no | `{report_id}` |

## 6. LLM adapter

```python
class LLMProvider(Protocol):
    name: str
    def generate_structured(self, *, task: LLMTask, schema: type[T], context: LLMContext,
                            tools: list[ToolSpec] = [], max_tokens: int, timeout_s: float) -> T: ...
```

- **Providers:**
  - `RuleBasedProvider` (default, no network)
  - `AnthropicProvider`, `OpenAICompatibleProvider` (also covers local Ollama / LM Studio servers)
  - Selected by `LLM_PROVIDER`; keys come from the environment / secret store.
- **Tasks:** `parse_objective`, `suggest_plan_adjustments`, `explain_results`. Each has a versioned prompt template in
  the repository and a Pydantic output schema. Outputs that fail validation are retried and then discarded.
- **What the LLM sees:**
  - schema
  - column names and types
  - summary statistics
  - findings
  - metrics

  Never raw rows unless the workspace explicitly enables `llm_sample_rows` (off by default). Column names and the
  user's objective are untrusted text (prompt-injection risk) and are passed as delimited data, never as instructions.
- **Limits:** per-run token budget, per-workspace daily budget, timeouts, and recorded cost and latency metrics.
- **Planner suggestions** are clamped: an LLM may suggest only registry-valid values, and the deterministic
  `experiment_planner` has the last word. Each accepted suggestion is a `PlanDecision(source="llm")` with its reason.

## 7. Checkpointing, resume and concurrency

- `thread_id = agent_run_id`. The checkpointer is `PostgresSaver` in schema `langgraph`.
- Celery tasks are `agent.advance(run_id)` and `agent.resume(run_id, payload)`. A PostgreSQL advisory lock on
  `run_id` guarantees that only one worker advances a run at a time.
- `graph_version` is stored. A run created under an older incompatible graph can be read but not resumed. It shows
  "re-plan required".
- Cancellation sets a flag. Nodes check it at boundaries, and the ML job checks it between model fits.

## 8. Observability of the agent

- An OpenTelemetry span per node and per tool call (attributes: run_id, state, tool, attempt, outcome; no data values).
- Metrics:
  - `agent_state_duration_seconds{state}`
  - `agent_runs_total{outcome}`
  - `agent_tool_calls_total{tool,status}`
  - `llm_requests_total{provider,task,status}`
  - `llm_tokens_total`
- The UI timeline is built from `agent_steps` + `tool_calls` + `run_events`, so what the user sees is exactly what was
  recorded.

## 9. Evidence for RQ1 (how much is automated)

Every step records whether it was automatic, LLM-assisted or user-decided (`PlanDecision.source`, approval
modifications). For each run you can report the share of decisions made automatically, how many needed the user, and
the time spent waiting for approval versus computing.
