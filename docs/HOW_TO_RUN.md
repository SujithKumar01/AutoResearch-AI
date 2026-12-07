# How to Run AutoResearch AI

*Every command you need, in order, with what to expect. Written for macOS (tested on a MacBook Air M4, November 2026).*

---

## 1. What you are going to run

The project has **two parts**. You can run either one, or both.

| Part | What it is | How you use it | Address |
|---|---|---|---|
| **A. The prototype** | The original single-user app: upload a table, run a complete ML experiment, read the report | Streamlit web app, or the command line | http://localhost:8502 |
| **B. The platform** | The new multi-user website: accounts, workspaces, projects, dataset upload, versions and profiling | Website + API + background workers + database | http://localhost:3100 |

The platform uses these local addresses. Everything binds to `127.0.0.1`, so only your own computer can reach them.

| Address | What runs there |
|---|---|
| http://localhost:3100 | Platform website |
| http://localhost:8100 | Platform API (interactive docs at http://localhost:8100/api/docs) |
| http://localhost:5050 | MLflow experiment tracking |
| localhost:5433 | PostgreSQL database |
| localhost:6380 | Redis (job queue) |
| localhost:8333 | SeaweedFS (S3 file storage) |
| http://localhost:8502 | Prototype (Streamlit) |

> All commands below are typed in the **Terminal** app. Lines starting with `#` are comments: you don't type them.

---

## 2. One-time installation

Do this once per computer.

### 2.1 Install the tools

| Tool | Why it is needed | How to install | Check it works |
|---|---|---|---|
| **Homebrew** | Installs the other tools | See https://brew.sh (one command on that page) | `brew --version` |
| **Docker Desktop** | Runs the database, queue, storage and MLflow | Download from https://www.docker.com/products/docker-desktop and open it once | `docker --version` and `docker compose version` |
| **uv** | Installs Python 3.12 and all Python packages | `brew install uv` | `uv --version` |
| **Node.js 24** | Runs the website | `brew install node@24` (or download from https://nodejs.org) | `node --version` (should print v24…) |
| **libomp** | Needed by XGBoost and LightGBM on macOS | `brew install libomp` | — |
| **git** | Version control | Already on macOS (`xcode-select --install` if missing) | `git --version` |

### 2.2 Give Docker enough memory

Open **Docker Desktop → Settings → Resources** and set **Memory to at least 8 GB**, then click *Apply & restart*. The
full platform uses about 1.5–2.5 GB, and training needs more headroom.

### 2.3 Set up the project

```bash
cd ~/Documents/AutoResearch-AI

# 1. Python 3.12 + every Python package (platform and prototype), exactly as pinned in uv.lock
make sync

# 2. Create the secrets file .env with random passwords (only once; it refuses to overwrite)
make env

# 3. Website packages
cd apps/web && npm install && cd ../..

# 4. Download the two research datasets (UCI Bank Marketing and Wine Quality) into data/raw/
uv run python scripts/download_data.py
```

What you should see:

- `make sync` ends without errors and creates the `.venv` folder.
- `make env` prints `wrote .env (mode 600)`.
- `npm install` ends with "added … packages".
- The data download lists the files saved in `data/raw/`.

> **Never share or commit `.env`.** It holds the database, Redis and storage passwords. `.env.example` shows the
> settings without any secrets.

---

## 3. Part A: Run the prototype

The prototype needs no Docker. It runs entirely on your Mac.

### 3.1 Streamlit web app

```bash
cd ~/Documents/AutoResearch-AI
make prototype
```

Open **http://localhost:8502**. Then:

1. In the sidebar choose **a sample dataset** (Bank Marketing or Wine Quality) or **upload** a CSV, Excel or Parquet file.
2. Check the **target column** (it is suggested automatically) and the task (auto / classification / regression).
3. Optionally open **Experiment settings** (models, metric, columns to exclude, column-type overrides, tuning,
   ensemble, imbalance handling, threshold) and **Missing values** (imputation method, per column if you like).
4. Click **▶ Run AutoResearch**. A full run takes about 1 minute (Wine) to 4 minutes (Bank). Untick tuning for a
   20-second run.
5. Read the tabs:
   - **Dataset**: column types and why
   - **Preprocessing**: how missing values were filled
   - **Results**: scores and charts
   - **Reliability**: the pass/warn/fail checks
   - **Agent trace**: each step and its timing
   - **Report**: downloadable

Stop it with **Ctrl + C** in the Terminal.

### 3.2 Command line

```bash
cd ~/Documents/AutoResearch-AI

# Classification: will the bank customer subscribe?
uv run python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y

# Regression: wine quality score
uv run python scripts/run_experiment.py --data data/raw/winequality-combined.csv --target quality

# Fast run (no tuning), dropping the "future" column, favouring recall
uv run python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y \
    --drop duration --no-tune --metric recall

# Exact re-run of an earlier experiment from its saved settings
uv run python scripts/run_experiment.py --config experiments/<run_id>/config.json --data data/raw/bank-additional-full.csv
```

Useful options (see all with `--help`):

| Option | What it does |
|---|---|
| `--data FILE` | The dataset (required) |
| `--target COLUMN` | The column to predict |
| `--task classification` / `regression` | Force the task type |
| `--drop COL1 COL2` | Leave columns out (e.g. ones recorded after the outcome) |
| `--metric f1` / `recall` / `accuracy` / `rmse` / `r2` | Choose the main score |
| `--no-tune`, `--no-ensemble`, `--no-threshold` | Switch off the performance boosters (faster) |
| `--n-iter 30` | Wider tuning search (slower) |
| `--imbalance auto` / `smote` / `class_weight` / `none` | How to handle a rare class |
| `--categorical COL`, `--numeric COL` | Correct a column's type |
| `--impute knn`, `--cat-impute missing_category`, `--impute-col age=mice` | Missing-value methods |
| `--seed 42`, `--cv-folds 5`, `--repeats 3`, `--max-rows 50000` | Experiment settings |
| `--mlflow` | Also log the run to MLflow |

Each run creates `experiments/<run_id>/` with `config.json`, `results.json`, `checks.json` and `report.md`.

### 3.3 Research evaluation scripts

```bash
# Hand-written "conventional" workflow for comparison (research question 2)
uv run python baseline/conventional_workflow.py

# Research questions 2 and 3 + consistency -> reports/evaluation_summary.md (takes several minutes; --quick is faster)
uv run python scripts/evaluate.py
uv run python scripts/evaluate.py --quick

# Missing-value method study -> reports/imputation_study.md
uv run python scripts/imputation_study.py
```

---

## 4. Part B: Run the platform

There are two ways. **Option 1** is best while developing: changes reload instantly. **Option 2** runs everything
in containers, the way a server would.

> Don't run both at once: they use the same ports. Stop one before starting the other.

### 4.1 Option 1: development mode (recommended)

**Step 1: start the infrastructure** (database, queue, storage, MLflow) in Docker:

```bash
cd ~/Documents/AutoResearch-AI
make infra-up
```

Wait until it prints that `postgres`, `redis`, `seaweedfs` and `mlflow` are **Healthy** (about 30–60 seconds the
first time, because images are downloaded and built).

**Step 2: prepare the database and storage** (safe to repeat; do it after every update that adds a migration):

```bash
make bootstrap
```

This applies the database migrations and creates the storage buckets.

**Step 3: open three Terminal windows or tabs** (⌘T), each in `~/Documents/AutoResearch-AI`, and run one command
in each:

| Terminal | Command | What it runs | Ready when you see |
|---|---|---|---|
| 1 | `make api` | The API on port 8100 | `Application startup complete` |
| 2 | `make worker` | The background worker (profiling, scheduled jobs) | `ready.` |
| 3 | `make web` | The website on port 3100 | `Ready in …` |

**Step 4: open http://localhost:3100.**

To stop: press **Ctrl + C** in each of the three Terminals, then run `make infra-down`.

### 4.2 Option 2: everything in containers

```bash
cd ~/Documents/AutoResearch-AI
make stack-up
```

The first time takes about 3–5 minutes (images are built). It waits until all **9 services** are healthy:

- postgres, redis, seaweedfs, mlflow
- api, web
- worker-ml, worker-agent, worker-default

The database migration runs automatically. Then open **http://localhost:3100**.

Check that everything is running:

```bash
docker compose -f infra/compose/compose.yaml --env-file .env --profile infra --profile app ps
```

Stop everything with `make stack-down`. Your data is kept. After changing code, run `make stack-up` again: it
rebuilds what changed.

### 4.3 Using the website

1. Go to **http://localhost:3100** and click **Get started**. Create an account (name, email, a password of at
   least 12 characters). You get your own workspace straight away.
2. On **Projects**, type a name (e.g. *Customer churn*) and click **Create**. Open the project.
3. Under **Add a dataset**, choose a CSV file (up to 200 MB). The name is filled in from the filename. Click
   **Upload dataset**.
4. You are taken to the **dataset page**. It shows *validating* for a few seconds while the worker checks and
   profiles the file, then updates by itself to show:
   - the **data-quality score** (0–100) with every deduction and its reason
   - **warnings** and the **likely target** column
   - every **column**: how it will be used and why, plus any type repairs
   - a **preview** of the first rows, and **Download original**
5. **Upload a new version** at the bottom of the page. Old versions never change.
6. Use the **workspace menu** (top right) to switch workspaces, and **Sign out** when done.
7. **System status** (top menu) shows whether the database, migrations, Redis and storage are all ready.

Extra tools while the platform runs:

- **API documentation** (try every endpoint): http://localhost:8100/api/docs
- **MLflow**: http://localhost:5050
- **Health checks**: http://localhost:8100/healthz and http://localhost:8100/readyz

### 4.4 Adding team members

Members are added by email, and the person must have signed up first. Until the members screen arrives (Phase 6),
do it from the browser console:

1. Sign in on http://localhost:3100 and open your workspace. The workspace ID is the part of the address after `/w/`.
2. Open the browser console: **⌥⌘J** in Chrome, or **⌥⌘C** in Safari (enable *Develop* in Safari settings first).
3. Paste this, after putting in your workspace ID and the person's email, and press Enter:

```javascript
fetch("/api/v1/workspaces/PUT-WORKSPACE-ID-HERE/members", {
  method: "POST",
  headers: { "Content-Type": "application/json",
             "X-CSRF-Token": document.cookie.match(/ar_csrf=([^;]+)/)[1] },
  body: JSON.stringify({ email: "friend@example.org", role: "member" }),
}).then((r) => r.json()).then(console.log);
```

The console prints the new member, or a clear error such as "No account uses that email".

Roles:

- **viewer**: can look
- **member**: can upload
- **admin**: manages people and can delete
- **owner**: everything

---

## 5. Tests and quality checks

```bash
cd ~/Documents/AutoResearch-AI

# 93 unit tests (platform + prototype), no services needed, ~1-2 minutes
make test
# 26 tests against the real database, Redis, storage and a worker (needs: make infra-up bootstrap)
make test-integration
make lint        # code style (Ruff)
make typecheck   # strict type checking (MyPy)
make web-check   # website: lint, type check, production build
make check       # lint + typecheck + test + web-check together
```

**End-to-end browser tests** (a robot uses the website like a person). The platform must be running, using
Option 1 or Option 2:

```bash
cd ~/Documents/AutoResearch-AI/apps/web
npx playwright install chromium   # once: downloads the test browser (~100 MB)
# 2 journeys: sign up -> project -> upload -> profile -> download -> v2 -> sign out
npx playwright test
```

Dependency security audits:

```bash
cd ~/Documents/AutoResearch-AI
uv export --frozen --no-hashes --all-packages --no-emit-workspace -o /tmp/req.txt && uv run pip-audit -r /tmp/req.txt --no-deps --disable-pip
cd apps/web && npm audit --omit=dev
```

---

## 6. Database migrations

The database structure is changed only through migrations, never by hand.

```bash
make migrate   # apply all pending migrations
# which version the database is at
uv run alembic -c packages/core/alembic.ini current
# do the code models match the database?
uv run alembic -c packages/core/alembic.ini check
# undo the last migration (careful)
uv run alembic -c packages/core/alembic.ini downgrade -1
# new migration (developers)
uv run alembic -c packages/core/alembic.ini revision --autogenerate -m "describe the change"
```

Always read a generated migration before applying it.

---

## 7. Settings (`.env`)

`make env` writes `.env` for you. You rarely need to change it. The most useful settings:

| Setting | Meaning | Default |
|---|---|---|
| `AR_ENV` | `development`, `test`, `staging` or `production` (production refuses unsafe settings) | `development` |
| `AR_LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |
| `AR_UPLOAD_MAX_BYTES` | Largest upload in bytes | 200 MB |
| `AR_UPLOAD_MAX_ROWS` / `AR_UPLOAD_MAX_COLUMNS` | Largest table | 2,000,000 / 500 |
| `AR_RATE_LOGIN_PER_MINUTE` | Sign-in attempts per minute per address | 10 |
| `AR_ACCESS_TOKEN_MINUTES` | How long a sign-in token lasts before it is refreshed | 15 |
| `AR_DATABASE_URL`, `AR_REDIS_URL`, `AR_S3_*` | Connection details (generated) | — |

After editing `.env`, restart the API and worker (or run `make stack-up` again).

---

## 8. Stopping, restarting and starting fresh

| I want to… | Command |
|---|---|
| Stop the development servers | **Ctrl + C** in each Terminal, then `make infra-down` |
| Stop the container stack | `make stack-down` |
| Start again later | `make infra-up` (+ `make api` / `make worker` / `make web`), or `make stack-up` |
| See infrastructure logs | `make infra-logs` (Ctrl + C to leave) |
| See one service's logs | `docker compose -f infra/compose/compose.yaml --env-file .env --profile infra --profile app logs -f api` |
| **Delete all platform data** (accounts, uploads, database) and start empty | `docker compose -f infra/compose/compose.yaml --env-file .env --profile infra --profile app down -v`, then `make infra-up` and `make bootstrap` |

> The last command **permanently deletes** every account, project and uploaded file in the local platform. The
> datasets in `data/raw/` and your code are not affected.

---

## 9. Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| `make infra-up` says a container is *unhealthy* | Docker has too little memory, or it is still starting | Give Docker ≥ 8 GB (section 2.2); wait a minute and run it again |
| "port is already allocated" / "address already in use" | Something else uses 3100, 8100, 5433, 6380, 8333, 5050 or 8502, or both run modes are on | Stop the other mode (`make stack-down` or Ctrl + C); find the program with `lsof -i :8100` |
| `/readyz` or the status page shows **migrations: error** | The database is behind the code | `make migrate` |
| Status page says **API unreachable** | The API is not running | `make api` (or `make stack-up`) |
| An upload stays on **validating** | No worker is running | Start `make worker` (or check `worker-default` in `make stack-up`) |
| "Too many requests" when signing in | Rate limit (10 per minute) or account lock after 5 wrong passwords | Wait the number of seconds shown |
| "run make env" error from Docker | `.env` is missing | `make env` |
| XGBoost / LightGBM import error (prototype) | OpenMP library missing on macOS | `brew install libomp` |
| Website shows an old version | Browser cache or old build | Hard refresh (⌘⇧R); restart `make web` |
| Playwright says the browser is missing | Test browser not installed | `cd apps/web && npx playwright install chromium` |
| Integration tests fail to connect | Infrastructure not running | `make infra-up && make bootstrap` |

---

## 10. Command cheat sheet

| Command | What it does |
|---|---|
| `make help` | List all commands |
| `make sync` | Install / update Python packages |
| `make env` | Create `.env` with random secrets (once) |
| `make prototype` | Run the prototype at http://localhost:8502 |
| `make infra-up` / `make infra-down` | Start / stop database, Redis, storage, MLflow |
| `make bootstrap` | Apply migrations + create storage buckets |
| `make migrate` | Apply migrations only |
| `make api` | API at http://localhost:8100 |
| `make worker` | Background worker |
| `make web` | Website at http://localhost:3100 |
| `make stack-up` / `make stack-down` | Everything in containers / stop it |
| `make test` / `make test-integration` | Unit tests / integration tests |
| `make lint` / `make typecheck` / `make web-check` | Code quality checks |
| `make check` | All checks except integration |

---

## 11. Where things are

```
AutoResearch-AI/
├── app.py, autoresearch/     the prototype (Streamlit app + ML engine)
├── scripts/                  download data, run experiments, evaluation, setup helpers
├── baseline/                 the conventional workflow for comparison
├── apps/
│   ├── api/                  the platform API (FastAPI)
│   ├── worker/               background workers (Celery): profiling, scheduled jobs
│   └── web/                  the website (Next.js) and its end-to-end tests (e2e/)
├── packages/core/            shared code: settings, database models, migrations, security, storage
├── infra/                    Docker Compose and Dockerfiles
├── tests/                    prototype tests and platform integration tests
├── data/raw/                 the downloaded datasets
├── experiments/              outputs of prototype runs (one folder per run)
├── reports/                  evaluation results
└── docs/                     all documents (this guide, architecture, reports, explanations)
```
