# Phase 2 report: authentication and data management

Date: 7 November 2026 · Status: **complete, awaiting review**. Every result below was run and observed on the
MacBook Air M4.

## 1. What a user can do now

1. **Create an account** (`/register`) and get a personal workspace, or **sign in** (`/login`). Sign out revokes the
   session on the server.
2. **Switch workspaces**, add members by email with a role (viewer, member, admin, owner), and read the audit log
   (admins).
3. **Create projects** to group work.
4. **Upload a CSV** with a progress bar. The original file is stored unchanged and versioned. It is validated and
   profiled in the background, and the page updates by itself when that finishes.
5. **See the dataset profile:**
   - a 0–100 quality score, where every deduction is listed with its evidence
   - warnings and the likely target column
   - every column with how it will be used and why
   - type repairs and a preview of the first rows
6. **Download the original** file byte for byte, and **upload new versions** (old versions never change).
7. **See why a file was rejected**: a code plus a plain explanation (for example `csv_parse_error`).

## 2. Completed functionality (by layer)

| Area | Details |
|---|---|
| Database (migration 0002) | `auth_sessions`, `user_identities`, `projects`, `datasets`, `dataset_versions`, `dataset_profiles`, `outbox`, `idempotency_keys`. Composite tenant foreign keys (a row can't point into another workspace, even by raw SQL). Version-content immutability trigger. "Workspace keeps an owner" deferred trigger. App-role grants. Up → down → up and `alembic check` are clean. |
| Passwords | Argon2id (64 MiB, t=3, p=4), run off the event loop; constant-time path for unknown emails; rehash on parameter change; rules: ≥ 12 chars, not repetitive, not the email name |
| Sessions | 15-minute JWT access cookie + opaque 14-day refresh cookie (stored as SHA-256, path-scoped to `/api/v1/auth`). Rotation on every refresh. **Reuse of an old refresh token revokes the whole family.** The session row is checked on every request (ADR-024). |
| CSRF | Double-submit token on every state-changing `/api/v1` request |
| Abuse controls | Redis rate limits (login, register, upload); exponential account lockout after 5 failures; identical errors for unknown email and wrong password |
| Authorization | `TenantContext` + role matrix in the service layer. Outsiders get **404** (no existence leak); members whose role is too low get **403**. Admins manage members; only owners grant or remove the owner role; the last owner can't leave. |
| Audit | register, login (success, denied, locked), logout, refresh-reuse, password change, workspace create, member add/role-change/remove, project create/update/delete, dataset upload/update/delete/download |
| Projects | CRUD, archive, soft delete, cursor pagination, unique names per workspace |
| Uploads | Streamed to disk with a hard byte limit (enforced while streaming, not only from `Content-Length`), SHA-256 on the way. Extension and content-type allowlists. Binary/archive/executable signatures rejected. Filename sanitised (paths, control and bidi characters removed; any language's letters kept). Opaque S3 key under the workspace prefix. `Idempotency-Key` replay and conflict detection. Transactional outbox + immediate dispatch + a 30-second safety-net dispatcher. |
| Profiling (worker) | Encoding detection (UTF-8, BOM, cp1252), delimiter sniffing (`, ; tab \|`), row and column limits, empty/duplicate header repair, the prototype's type-repair and column rules (reused, ADR-004), the quality score of SYSTEM_DESIGN §2.3, warnings, target candidates, and a preview with formula injection neutralised. Idempotent on redelivery; unexpected errors become a clear rejection rather than a stuck job. |
| Web | Sign-in/sign-up (React Hook Form + Zod), workspace switcher, projects page with counts, project page with datasets table and upload, Dataset Studio (versions, status polling, quality card, columns table, type repairs, preview, download, new version). Transparent token refresh, CSRF header, and no open redirect after login. |

## 3. Tests executed and results

| Suite | Result |
|---|---|
| Unit (platform 76 + prototype 17) | **93 passed** |
| Integration (real PostgreSQL, Redis, S3, Celery) | **26 passed**, including:<br>- register → login → refresh rotation → logout<br>- **refresh-token reuse revokes the family**<br>- identical login errors and lockout with `Retry-After`<br>- per-IP rate limit<br>- password change signs out other sessions<br>- projects CRUD and pagination<br>- viewer is blocked from writing<br>- last owner protected<br>- upload → profile → preview → **byte-identical download** → v2<br>- rejected file reason<br>- abuse uploads: zip, ELF, `.exe`, wrong content type, empty, over-limit<br>- idempotent upload<br>- **every route with an ID, called by an outsider, returns 404** (generated from the OpenAPI document; 20+ operations)<br>- the database refuses cross-tenant links<br>- a real worker profiles an upload via the outbox |
| End to end (Playwright, Chromium) | **2 passed** against native servers *and* against the full container stack: sign-up → project → upload → profile → column decisions → download → v2 → sign out (server-side 401); rejected file explanation |
| Static | Ruff clean, MyPy strict clean (41 files), ESLint + `tsc` clean, `next build` clean |
| Drift | `alembic check` clean; OpenAPI document and generated TypeScript types regenerated |
| Audits | pip-audit: 0 known vulnerabilities; `npm audit --omit=dev`: 0 |
| Containers | All 9 services healthy; profiling runs in the containerised worker; request IDs flow from API to worker logs |

## 4. Problems found and fixed

| Problem | Fix |
|---|---|
| **Uploads stayed "validating" forever.** The API's producer had no routing table and sent jobs to Celery's built-in `celery` queue. | Shared `QUEUES`/`ROUTES` in core and a regression test (ADR-025). This was caught by the real-worker integration test. |
| Containerised workers crashed: importing the prototype profiler pulls in scikit-learn | Full ML stack in the worker + `libgomp1` (ADR-026) |
| Agent worker at 439/512 MB | Concurrency 2 and 768 MB limit (now ~300 MB) |
| Build failed: `useParams` outside Suspense (Next.js 16 Cache Components) | Suspense around the user menu and the workspace layout (per the bundled docs) |
| Font fell back to a serif face | shadcn init wrote `--font-sans: var(--font-sans)`; it now points at Geist |
| Non-English letters removed from filenames | Filename rule now keeps letters from any script |
| E2E tests matched hidden copies of previous pages | Next.js keeps recent routes mounted but hidden; locators now filter to visible elements |
| `.local` test emails rejected by the email validator | It correctly refuses reserved domains; tests use `example.org` |
| MyPy began checking the prototype package | Prototype excluded from strict typing (it is used, not rewritten) |

## 5. Security considerations

- **Enforced in tests:**
  - cross-tenant 404 on every ID route
  - CSRF
  - session revocation
  - refresh-token reuse detection
  - lockout
  - rate limits
  - upload abuse
  - least-privilege database role
  - immutable dataset content
  - append-only audit log
- **Never returned by the API:** storage keys, bucket names, paths, stack traces.
- **Previews escape spreadsheet formulas**, so a downloaded preview can't execute in Excel.
- **Cookies:** `HttpOnly` (session), `SameSite=Lax`, `Secure` everywhere except plain-HTTP local development.
- **Known gaps (tracked):**
  - no email verification or password reset by email (needs an email service)
  - no MFA
  - login rate limits are per IP (a distributed attack is only slowed by the per-account lockout)
  - the rate limiter fails open if Redis is down (logged)

## 6. Files created or modified

- **core:**
  - created: `models/{auth,projects,ops}.py`, `security.py`, `tenancy.py`, `jobs.py`, `audit.py`, `text.py`, migration `0002`
  - updated: `settings.py` (auth, rate and upload limits), `db.py` (sync sessions), `storage.py` (streaming downloads)
- **api:**
  - created: `deps.py`, `schemas.py`, `services/auth.py`, `routers/{auth,workspaces,projects,datasets}.py`
  - updated: `errors.py` (404/403/bad cursor mapping), `resources.py`, `main.py`
- **worker:** `profiling.py`, `tasks.py` (profiling + outbox dispatcher), `celery_app.py` (shared routes, beat schedule)
- **web:**
  - created: `lib/api/client.ts` (CSRF, refresh, upload with progress, typed errors), `lib/auth.tsx`,
    `components/{auth-form,user-nav,upload-box,status-badge}.tsx`, pages `/login`, `/register`, `/w/[ws]`,
    `/w/[ws]/projects/[projectId]`, `/w/[ws]/datasets/[datasetId]`, Playwright config + 2 tests + a synthetic fixture
  - added shadcn components: input, label, table, progress, alert, textarea
- **tests:** `tests/integration/test_auth_and_datasets.py`, `packages/core/tests/test_security_and_text.py`,
  `apps/worker/tests/test_profiling.py`, additions to API and worker tests
- **infra and CI:**
  - Dockerfile (prototype package, `libgomp1`), compose (beat on the default worker, agent worker sizing),
    Makefile (`PYTHONPATH` for the worker)
  - CI: `alembic check` and a Playwright end-to-end job
- **docs:**
  - this report; ADR-023 to ADR-026
  - updated: API_DOCUMENTATION (upload contract, status), DATABASE_SCHEMA (implemented tables, idempotency keys,
    preview), ROADMAP, README

## 7. Known issues

- **Not committed to git, so CI has still never run on GitHub.** Every CI step was run locally except gitleaks,
  Trivy and the GitHub e2e job itself.
- **The Python image is 1.76 GB** because API and workers share it. Phase 8 splits a slim API image from the ML
  worker image.
- The `artifacts` table (models, predictions, reports) arrives in Phase 3 with the first artifacts.
- Benchmark dataset import (`POST …/datasets/benchmarks`) is deferred to Phase 7. Upload the UCI CSVs for now.
- Retention purge (hard delete after N days) is designed but not built. Deletes are soft for now.
- The Next.js dev server logs an informational "could not validate instant navigation" message for `/w/[ws]`. It is
  dev-only and does not affect builds or behaviour.
- The prototype is still at the repository root (ADR-020). The move waits for a git baseline.

## 8. Next: Phase 3 plan (ML execution engine)

1. Ask to commit, then move `autoresearch/` → `packages/engine` (`autoresearch_engine`) with its 17 tests green.
2. Typed `ExperimentConfigV1` (API_DOCUMENTATION §6) with server-side validation and a cost estimate:
   `POST /experiment-configs/validate`, registry endpoints for models and metrics.
3. Migration 0003:
   - `experiment_configs` (immutable, hashed), `experiments`, `model_runs`, `run_events`, `artifacts`
4. `engine.execute` on the `ml` queue:
   - progress events and cooperative cancellation
   - PR-AUC, residual diagnostics, feature importance
   - "why this model won" selection text
5. MLflow logging with run IDs linked to experiments; model and predictions artifacts in S3.
6. SSE progress stream with PostgreSQL replay.
7. Web: Experiment Studio (configure from the dataset's profile), live run page, results leaderboard with a
   confusion matrix and residual plot.
8. Tests: config validation, engine on Bank/Wine samples against the prototype's numbers, cancel, SSE replay,
   cross-tenant checks for the new routes, and an e2e run.
