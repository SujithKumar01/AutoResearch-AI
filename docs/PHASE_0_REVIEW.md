# Phase 0 review: architecture and planning

Date: 7 November 2026 · Status: **awaiting review**. No platform code has been written; implementation starts with
Phase 1 after approval.

## 1. Completed

| Deliverable | Where |
|---|---|
| Repository and environment inspection | §3 below, [DEPENDENCIES §1](DEPENDENCIES.md#1-development-machine) |
| Complete architecture: context, containers, components, flows, environments, M4 resource plan | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Subsystem design: engine, datasets and quality score, leakage strategy, reproducibility, jobs, security, comparison, observability, testing | [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md) |
| Monorepo directory structure (directories + purpose READMEs) | `apps/`, `packages/`, `infra/`, `research/`, `tests/`, `.github/workflows/` |
| Database schema (25 tables, ERD, enums, integrity rules, roles, migrations) | [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) |
| API contracts (conventions, errors, ~70 endpoints, SSE, ExperimentConfig v1) | [API_DOCUMENTATION.md](API_DOCUMENTATION.md) |
| Agent state machine, state schema, per-state contracts, tool registry, LLM adapter, checkpointing | [AGENT_DESIGN.md](AGENT_DESIGN.md) |
| Development roadmap with core/stretch split, calendar, exit criteria, risks, production gaps | [ROADMAP.md](ROADMAP.md) |
| Mermaid diagrams (8): context, containers, modules, 2 sequences (upload, agent run), ERD, agent states, evaluation boundary | in the documents above |
| Engineering decisions (17 ADRs) | [DECISIONS.md](DECISIONS.md) |
| Dependencies with verified compatibility | [DEPENDENCIES.md](DEPENDENCIES.md) |

## 2. Decisions that need your review

1. **SeaweedFS instead of MinIO** for local S3 (ADR-003). MinIO's Docker Hub image is no longer pullable.
2. **Python 3.12**, **TypeScript 5.9.3**, **ESLint 9** instead of the newest majors (ADR-002, ADR-013). The newest
   majors break current tooling.
3. **Reuse the prototype engine** (ADR-004) rather than rewriting it.
4. **The LLM is optional**; the agent is a fixed graph and works fully rule-based (ADR-005).
5. **Keep LightGBM + SMOTE** as engine extras beyond the prompt's model list (ADR-017).
6. **Capstone core vs stretch** split in [ROADMAP §1](ROADMAP.md#1-reality-check-on-scope). Ten weeks is not enough for
   every listed feature at good quality.
7. Who owns which phase (the roadmap assumes person A = backend/infra, person B = frontend).

## 3. Commands executed

| Command | Result |
|---|---|
| `sw_vers`, `sysctl` | macOS 26.3.1, Apple M4, 10 cores (4P+6E), 16 GB RAM; 112 GB free disk |
| tool version checks | Node 24.13.0, npm 11.18.0, corepack (no pnpm yet), uv 0.10.2, Docker 29.7.2 + Compose v5.4.0 (VM 8 GB, 10 CPU), git 2.50.1 |
| `git status` | repository initialised, **no commits**; all prototype files untracked |
| `uv pip compile` (37 backend packages, Python 3.12) | resolved with no conflicts |
| `npm view …` + `npm install --dry-run` | first attempt failed (TypeScript 7 / ESLint 10 peer conflicts); resolved cleanly with TS 5.9.3 + ESLint 9.39.5 |
| `docker manifest inspect` (9 images) | arm64 available for postgres:18, redis:8.2, seaweedfs:4.00, mlflow:v3.18.0, prometheus, grafana, otel collector; **minio/minio: access denied** |
| `pytest` (prototype) | **17 passed** after adding the new directories (nothing existing was changed) |

## 4. Files created or modified

Created:

- `docs/ARCHITECTURE.md`, `SYSTEM_DESIGN.md`, `DATABASE_SCHEMA.md`, `API_DOCUMENTATION.md`, `AGENT_DESIGN.md`,
  `DECISIONS.md`, `DEPENDENCIES.md`, `ROADMAP.md`, `PHASE_0_REVIEW.md`
- README files in `apps/web`, `apps/api`, `apps/worker`, `packages/core`, `packages/engine`, `packages/agent`,
  `infra/compose`, `infra/docker`, `infra/observability`, `infra/aws`, `research`, `tests`, `.github/workflows`

Modified: `README.md` (pointer to the platform design).

Not touched: all prototype code (`autoresearch/`, `app.py`, `scripts/`, `baseline/`, `tests/test_pipeline.py`).

## 5. Security considerations captured

Argon2id; rotating refresh tokens with reuse detection; httpOnly cookies plus CSRF; RBAC in the service layer;
tenant-filtered repositories plus composite foreign keys; 404 for cross-tenant access; upload hardening; no storage
paths in responses; append-only audit log; joblib artifact safety; LLM prompt-injection containment (read-only tools,
validated outputs); secrets only from the environment and refused defaults in production; dependency and image scanning
in CI. See [SYSTEM_DESIGN §6](SYSTEM_DESIGN.md#6-security-and-multi-tenancy).

## 6. Known issues and open questions

- Mermaid diagrams were written for GitHub's renderer and have not been machine-validated with mermaid-cli yet. That
  happens in CI in Phase 1.
- Package versions are "latest compatible on 7 Nov 2026". Exact pins are frozen in lock files in Phase 1.
- SHAP on arm64 + Python 3.12 resolves but has not been installed yet (Phase 3).
- No LLM provider has been chosen. Rule-based is the default; pick a provider if you want LLM explanations
  (Phase 5 stretch).
- The roadmap is tight. R1 (scope) is the biggest risk.

## 7. Next: Phase 1 plan

See [ROADMAP §2.1](ROADMAP.md#21-phase-1-detailed-plan-next-after-review). The first step is to commit the current
prototype as a baseline, then restructure without changing behaviour.
