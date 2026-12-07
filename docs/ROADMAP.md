# Development roadmap

Status: **aligned to the official Gantt chart** (updated 8 November 2026). Project duration 26 October 2026 –
**4 January 2027** (final report deadline), in four two-week sprints with milestones M1 9 Nov, M2 23 Nov, M3 7 Dec,
M4 21 Dec. Christmas holidays fall around 24–27 Dec. This leaves about **8 weeks** after Sprint 1.

## 1. Reality check on scope

The full specification (multi-tenant SaaS, LangGraph agent, MLflow, observability stack, CI/CD, Playwright, security
testing, research study) is more than two people can finish *well* in 8 weeks alongside the written report. The plan
therefore has an explicit **capstone core**, which must be finished and demonstrable, and **stretch** items, done only
if the core is on schedule. Each phase ends with a runnable system, so stopping early still leaves a working product.

| Capstone core (must) | Stretch (if time allows) |
|---|---|
| Email/password auth, personal + shared workspaces, RBAC, tenant isolation tests | OIDC login, PostgreSQL RLS |
| Projects, CSV upload, versioning, profiling, quality score | Retention purge UI, storage quotas UI |
| Engine with config v1, MLflow, PR-AUC, residuals, feature importance | SHAP, custom objectives beyond F-beta / recall@precision |
| Leakage findings with severity and evidence; corrupted-dataset suite | Temporal leakage with real time-series benchmark |
| Reproducibility: rerun + 4-way classification | Cross-architecture reproducibility study |
| LangGraph agent, rule-based provider, approval interrupt, checkpoint resume | LLM provider (objective parsing + explanations) |
| Celery queues, SSE progress, cancel | Autoscaling, priority queues |
| Web: dashboard, dataset studio, agent workspace, results, reliability, reports | Settings for storage and API, experiment-history filters |
| Conventional comparison (matched) + RQ1–RQ3 results; RQ4 user study | Load testing |
| Docker Compose, GitHub Actions (lint, types, tests, audits, image build + scan) | Grafana dashboards beyond the basics, alert rules, AWS IaC |

## 2. Gantt chart alignment

The **Gantt chart is the official plan**. Its 13 tasks are the commitments we report against (status sheet:
`docs/progress-report-1/Status_Sheet.xlsx`). The platform phases from Phase 0 are mapped onto the same sprints and
milestones. Platform work is extra and never replaces a Gantt task.

### 2.1 Gantt tasks and status (8 Nov 2026)

| Sprint | Dates | Gantt task | Status |
|---|---|---|---|
| 1 | 26 Oct – 9 Nov | Dataset familiarisation, profiling & basic EDA | ✅ Done |
| 1 | 26 Oct – 9 Nov | Repository setup (GitHub) & VS Code workspace | 🟡 In progress: workspace file done; **first commit + GitHub push by M1 (9 Nov)** |
| 1 | 26 Oct – 9 Nov | Baseline cleaning & scikit-learn preprocessing design | ✅ Done |
| 2 | 9 – 23 Nov | Automatic task detection | ✅ Done early |
| 2 | 9 – 23 Nov | Baseline models (Logistic/Linear Regression, Decision Tree) | ✅ Done early |
| 2 | 9 – 23 Nov | Automated metric evaluation engine | ✅ Done early |
| 3 | 23 Nov – 7 Dec | Advanced models (Random Forest, XGBoost) | ✅ Done early |
| 3 | 23 Nov – 7 Dec | Reliability & data leakage check modules | ✅ Done early (prototype) |
| 3 | 23 Nov – 7 Dec | Reproducibility logging (seeds, config capture) | ✅ Done early (prototype) |
| 4 | 7 – 21 Dec | Streamlit interactive dashboard | ✅ Done early |
| 4 | 7 – 21 Dec | Experiment summary report generator (PDF/Markdown) | 🟡 Markdown done; **PDF export to do** |
| 4 | 7 – 21 Dec | Comparative evaluation vs. manual ML baseline | 🟡 First results; **final matched study to do** |
| Final | 22 Dec – 4 Jan | Final report writing, review & submission | ⬜ Not started |

### 2.2 Sprint plan from now on

| Sprint / milestone | Dates | Gantt work | Platform work (extra) | Exit criteria (verified, not claimed) |
|---|---|---|---|---|
| **Sprint 1 → M1** | to 9 Nov | GitHub repository: first commit and push; VS Code workspace ✅ | Phases 0–2 ✅ done (architecture, foundation, accounts and datasets) | Repo on GitHub; CI runs; progress report 1 submitted |
| **Sprint 2 → M2** | 9 – 23 Nov | Gantt tasks already done; polish task detection and metric engine for the platform | **Phase 3 ML engine on the platform:** `autoresearch/` → `packages/engine`; config v1 + validation; `worker-ml` runs experiments; MLflow linked; live progress (SSE); results page | An experiment started on the website finishes with the same numbers as the prototype; all tests green |
| **Sprint 3 → M3** | 23 Nov – 7 Dec | Reliability & leakage modules, reproducibility logging on the platform | **Phase 4:** structured findings (severity, evidence, recommendation), corrupted-dataset test suite, rerun classification. **Phase 5 core:** rule-based agent with the plan-approval step (LLM optional) | Injected problems detected on the platform; rerun classified exact / within tolerance; plan → approve → run works end to end |
| **Sprint 4 → M4** | 7 – 21 Dec | **PDF report export**; dashboard polish; **final matched comparison vs. manual baseline** | **Phase 6 (core screens):** results charts, reliability centre, history. **RQ4 user study** (5–10 classmates) | PDF report downloadable; comparison table with confidence intervals; user-study data collected |
| **Final period** | 22 Dec – 4 Jan | **Final report writing, review & submission** | Feature freeze from 22 Dec: bug fixes and documentation only; demo video; tagged release | Report submitted by 4 Jan |

**Dropped or moved to "after the capstone"** (not in the Gantt chart, and too large for the remaining time):

- full observability stack (Grafana dashboards, alerts)
- OIDC/SSO and MFA
- load testing
- AWS deployment
- LLM provider integration beyond a simple optional Ollama explanation

These stay documented as future work.

## 3. Technical risks

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Scope too large for the time (deadline 4 Jan) | high | high | Gantt tasks first; platform work only after them; feature freeze 22 Dec; runnable at every phase; check status sheet at every milestone |
| R2 | 16 GB RAM pressure with the full stack + browser + training | medium | medium | native apps in dev, memory limits, `obs` profile optional, `max_rows`, ML concurrency 1 |
| R3 | MinIO images unavailable | **confirmed** | low | SeaweedFS behind the storage adapter (ADR-003) |
| R4 | Toolchain majors ahead of plugins (TypeScript 7, ESLint 10) | **confirmed** | low | pinned TS 5.9.3 and ESLint 9 (ADR-013) |
| R5 | LangGraph checkpoint/interrupt edge cases (resume after deploy, double resume) | medium | high | advisory lock per run; graph_version; integration tests for crash-resume |
| R6 | Celery job lost or duplicated | medium | high | acks_late, idempotency keys, outbox, status checks |
| R7 | Agent comparison looks biased | medium | high (academic) | protocol fixed in advance, matched budgets, a strong conventional baseline, all results reported |
| R8 | SHAP/numba wheel problems on arm64 or Python 3.12 | low | low | optional feature flag |
| R9 | Cross-tenant data exposure bug | low | critical | composite FKs, tenant-filtered repositories, generated cross-tenant tests for every route |
| R10 | LLM cost, unavailability or prompt injection | medium | medium | optional by design; rule-based default; read-only tools; validated outputs; budgets |
| R11 | Unsafe model files (joblib/pickle) | medium | high | load only our own artifacts, verified by hash; never accept uploaded models; download warning |
| R12 | Floating-point differences across machines confuse reproducibility results | high | low | tolerance classes and environment diff in the report |
| R13 | The RQ4 user study is left too late | medium | high (academic) | consent form and questions prepared in Sprint 3; sessions in Sprint 4 (before 21 Dec) |

## 4. Definition of done (every phase)

- Code merged with CI green (lint, types, tests). No skipped tests without a linked issue.
- New behaviour has tests that use real services where relevant.
- Docs updated: architecture changes, API changes and the changelog.
- `make dev` brings up a runnable system and the demo path for that phase works end to end.
- A phase report covering:
  - completed functionality
  - files changed
  - decisions
  - commands
  - tests and their results
  - security notes
  - known issues
  - next plan

## 5. What production would still need

Even when every phase is complete, a real commercial deployment would still need the following. They are documented
honestly and are not claimed as done:

- managed secrets and key rotation, KMS-encrypted storage, backups with tested restores, point-in-time recovery
- high availability (multi-AZ database, several API and worker replicas), disaster-recovery plan
- penetration test, formal threat model sign-off, dependency SLAs
- SSO/OIDC with enterprise IdPs, MFA, account recovery by email (email delivery service)
- GDPR processes: data processing agreement, data export and erasure workflows, data residency
- 24/7 on-call, SLOs and error budgets, incident runbooks
- load and soak testing at target scale; cost monitoring
- WAF/CDN, DDoS protection
- legal: terms of service, privacy policy
