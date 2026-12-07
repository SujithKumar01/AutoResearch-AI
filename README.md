# AutoResearch AI

**Design and Evaluation of an Autonomous Data Science Agent for Reliable Machine Learning Experimentation**

Master's capstone project · Ruchitha Sidde (24019945), Sujith Kumar Thangella (98816465) · Supervisor: Dr. Humera Noor Minhas

AutoResearch AI takes a tabular dataset and runs a complete, controlled machine-learning experiment:
it profiles the data, detects the task, builds a leak-safe preprocessing pipeline, trains a fixed set of
candidate models, **checks whether the experiment was run correctly**, compares the models and writes a report.

> **Platform version (being built).** The project is growing into a multi-user platform: Next.js + FastAPI +
> LangGraph agent + Celery workers + PostgreSQL + MLflow. Phases 0–2 are done: architecture, foundation, and
> accounts, workspaces, projects and dataset upload with profiling. See [`docs/PHASE_2_REPORT.md`](docs/PHASE_2_REPORT.md) and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
> The Streamlit prototype described further down keeps working alongside it.

## Platform quick start

**Full step-by-step instructions** (installing the tools, every command, what you should see, troubleshooting):
[`docs/HOW_TO_RUN.md`](docs/HOW_TO_RUN.md), also as a Word file: `docs/HOW_TO_RUN.docx`.

Needs Docker Desktop, [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
cd ~/Documents/AutoResearch-AI
make env              # once: creates .env with random secrets (git-ignored)
make sync             # Python workspace (platform + prototype) from uv.lock
make infra-up         # PostgreSQL, Redis, S3 (SeaweedFS), MLflow in Docker
make bootstrap        # database migrations + storage buckets

make api              # terminal 1: API on http://localhost:8100   (docs: /api/docs)
make worker           # terminal 2: background worker (all queues)
make web              # terminal 3: web app on http://localhost:3100  (cd apps/web && npm install, first time)
```

Then open http://localhost:3100, create an account, add a project and upload a CSV.

Or run everything in containers: `make stack-up` (web on :3100, API on :8100, MLflow on :5050), then `make stack-down`.
Checks: `make test` (unit + prototype), `make test-integration` (needs infra), `make lint`, `make typecheck`,
`make web-check`, and end-to-end with `cd apps/web && npx playwright test` (needs the app running). `make help` lists all commands.

## Prototype quick start

```bash
cd ~/Documents/AutoResearch-AI
uv venv --python 3.12 .venv && uv pip install -r requirements.txt   # or: python -m venv .venv && pip install -r requirements.txt
source .venv/bin/activate

python scripts/download_data.py      # UCI Bank Marketing + Wine Quality -> data/raw/
streamlit run app.py                 # web interface
```

XGBoost is optional. On macOS it needs `brew install libomp`; without it the other models still run.

### Command line

```bash
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y --drop duration
python scripts/run_experiment.py --data data/raw/winequality-combined.csv --target quality
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y --no-tune   # fast, default settings
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y --metric recall
python scripts/run_experiment.py --config experiments/<run_id>/config.json --data <same file>   # exact re-run
```

Each run writes `experiments/<run_id>/` with `config.json`, `results.json`, `checks.json` and `report.md`.

### Evaluation (research questions)

```bash
python baseline/conventional_workflow.py   # hand-written workflow for comparison (RQ2)
python scripts/evaluate.py                 # RQ2 + RQ3 + consistency -> reports/evaluation_summary.md
pytest                                     # unit + end-to-end tests
```

## Workflow (proposal §6)

| # | Stage | Module |
|---|---|---|
| 1 | Upload dataset | `app.py`, `autoresearch/data_loader.py` |
| 2 | Analyse structure, columns, data quality | `autoresearch/profiler.py` |
| 3 | Detect classification vs regression | `profiler.detect_task` |
| 4 | Leak-safe preprocessing pipeline | `autoresearch/preprocessing.py` |
| 5 | Select candidate models (controlled set) | `autoresearch/models.py` |
| 6 | Run experiments (CV + held-out test + repeated splits) | `autoresearch/runner.py` |
| 7 | Evaluate with task-appropriate metrics | `autoresearch/evaluation.py` |
| 8 | Reliability and reproducibility checks | `autoresearch/reliability.py` |
| 9 | Compare models | `autoresearch/agent.py` |
| 10 | Generate report | `autoresearch/report.py` |
| 11 | Display in Streamlit | `app.py` |

Tracking (config, dataset SHA-256, package versions, optional MLflow) lives in `autoresearch/tracking.py`.
`autoresearch/agent.py` runs every stage and records a timed trace showing which stages ran automatically
and where the user stepped in (RQ1).

## Models

| Classification | Regression |
|---|---|
| Baseline (most frequent class) | Baseline (mean) |
| Logistic Regression | Linear Regression, Ridge Regression |
| Decision Tree | Decision Tree Regressor |
| Random Forest | Random Forest Regressor |
| Extra Trees | Extra Trees Regressor |
| Hist Gradient Boosting | Hist Gradient Boosting Regressor |
| XGBoost, LightGBM (if installed) | XGBoost, LightGBM (if installed) |
| Ensemble of the 3 best | Ensemble of the 3 best |

The dummy baseline is always included so every result can be checked against "no skill".
The best model is chosen on **cross-validation score on the training set**, never on the test set.

### Performance boosters (on by default)

| Booster | What it does | Effect |
|---|---|---|
| Hyperparameter tuning | Randomised search over a fixed range per model (`n_iter` settings, 3-fold CV, on up to 10,000 training rows); includes `class_weight="balanced"` for imbalanced classes | Bank F1 +, Wine R² + |
| Ensemble (top 3) | Averages the predictions (soft voting) of the three best models by CV | Usually the most stable model |
| Decision-threshold tuning | Binary classification: picks the probability cut-off (instead of 0.5) that maximises the primary metric on out-of-fold training predictions | Large F1/recall gains on imbalanced data |

| Class-imbalance handling | When the minority class is under 35% of rows: `auto` lets CV choose, per model, between no balancing, class weights and **SMOTE**; `smote` / `class_weight` / `none` force one | Churn F1 0.625 (none) → 0.635 (SMOTE) |

All of these are chosen using training data only; reliability checks confirm it. SMOTE runs inside an
imbalanced-learn Pipeline, so synthetic rows are only ever created from training folds. Validation and test
rows are always real (oversampling before splitting is a well-known source of inflated scores).

## Missing values

Each column with gaps gets its own method, chosen on the training data only (`autoresearch/imputation.py`).
The imputer first measures **how well the other columns predict this column** (cross-validated R² of a linear
model and a small tree model), then applies:

| Column situation | Method | Why |
|---|---|---|
| Numeric, not predictable (R² < 0.2), < 5% gaps, symmetric | **Mean** | Cheap; nothing better is available |
| Numeric, not predictable, < 5% gaps, skewed / outliers | **Median** | Not pulled by extreme values |
| Numeric, not predictable, ≥ 5% gaps | **Median + "was missing" flag** | The fact it is blank may itself predict the target |
| Numeric, predictable, linear relationship | **MICE** (chained Bayesian ridge) | Uses all other columns together |
| Numeric, predictable, non-linear, moderate (R² < 0.6), ≤ 20k rows | **KNN** (5 most similar rows) | Captures local patterns without a model |
| Numeric, predictable, non-linear and strong, or > 20k rows | **Model-based** (chained extra trees) | Captures curves and interactions; scales better than KNN |
| Categorical, < 5% gaps | **Mode** | Most frequent category |
| Categorical, ≥ 5% gaps | **Add a "Missing" category** | Keeps missingness as information |

Every numeric column with ≥ 5% gaps also gets a 0/1 `<column>_was_missing` feature.
You can force one method for all columns or choose per column: in the app (sidebar → **Missing values**) or with
`--impute mice`, `--cat-impute missing_category`, `--impute-col age=knn city=mode`.

`python scripts/imputation_study.py` removes values from Wine Quality on purpose and scores every method against the
true values (`reports/imputation_study.md`). Main findings: prediction-based methods fill predictable columns far more
accurately than mean/median (average error about 0.6 vs 1.0 of a standard deviation), even when only 2% is missing.
KNN, MICE and model-based are close to each other. A column missing not-at-random (47%) can't be recovered by any
method, which is what the "was missing" flag is for. Losing the data costs more R² than the choice of method.

## Column type detection

Real files often store types badly. Before modelling, every dataset goes through a repair pass and
each column gets a decision plus a reason (shown in the app's Dataset tab and in the report):

| Situation | Example | Decision |
|---|---|---|
| Numbers stored as text, with blanks | `TotalCharges` = `"29.85"`, `" "` | numeric; blanks → missing |
| Currency / thousands / percent text | `"$1,200"`, `"15%"` | numeric |
| Missing-value markers | `?`, `N/A`, `null`, `-`, empty | missing |
| Numeric 0/1 (or any two-value) flag | `SeniorCitizen` | categorical (yes/no flag) |
| Dates stored as text | `"2021-03-04"` | year / month / day / weekday features |
| Unique per row | `customerID` | dropped (identifier) |
| One value only | | dropped (constant) |
| Whole numbers with ≤ 10 levels | `rating` 1–5 | numeric (ordered), flagged so you can check |

A whole-number column with a few levels can be a count (keep numeric) or a code such as region 1–8
(should be categorical); no rule can tell these apart from the numbers alone. Override any decision with
**Treat as categorical / Treat as numeric** in the app, or `--categorical col1 col2` / `--numeric col` on the
command line.
They can be switched off in the app sidebar or with `--no-tune`, `--no-ensemble`, `--no-threshold`
(and `--n-iter 30` for a wider search). Full runs take about 1 minute (Wine) and 4 minutes (Bank) on a 10-core laptop;
`--no-tune` takes about 20 seconds.

**Trade-off:** you cannot push accuracy, precision and recall up all at once. Moving the threshold to catch more
"yes" customers (higher recall) also flags more false positives (lower precision). The tool optimises the
**primary metric** you choose: F1 balances precision and recall, `--metric recall` favours catching positives,
`--metric accuracy` favours overall correctness.

## Reliability and reproducibility checks

| Check | Catches |
|---|---|
| Target excluded from features | target accidentally used as an input |
| ID / constant / free-text columns removed | row identifiers leaking order or identity |
| Single-feature leakage scan | a column that alone predicts the target almost perfectly |
| Train/test separation | rows shared between train and test |
| Duplicate rows across train/test | identical records on both sides of the split |
| Class proportions in split | unrepresentative test set |
| Leak-safe preprocessing | scalers/encoders fitted on test data |
| Metric suits the task | e.g. accuracy on heavily imbalanced classes |
| Class balance, dataset size, missing target | data-quality risks |
| Beats the dummy baseline | models that learned nothing useful |
| Overfitting (train vs test) | large train/test gap |
| Cross-validation agrees with test | lucky or unlucky test split |
| Same-seed reproducibility | non-deterministic steps |
| Stability across splits | results that depend on one particular split |

## Results (seed 42, 5-fold CV, held-out test set)

**Bank Marketing** (classification, 41,188 rows, 11% "yes")

| Version | Best model | F1 | Recall | Precision | Balanced acc. | Accuracy | ROC-AUC |
|---|---|---|---|---|---|---|---|
| Before (default settings) | XGBoost | 0.624 | 0.58 | 0.68 | 0.77 | 0.921 | 0.955 |
| After (tuned + threshold) | Random Forest + threshold 0.62 | **0.671** | **0.80** | 0.58 | **0.86** | 0.912 | 0.953 |

**Wine Quality** (regression, red + white, 6,497 rows)

| Version | Best model | R² | RMSE | MAE |
|---|---|---|---|---|
| Before (default settings) | Random Forest | 0.498 | 0.609 | 0.436 |
| After (tuned + ensemble) | Ensemble (Extra Trees, LightGBM, Random Forest) | **0.525** | **0.592** | **0.427** |

Wine quality is a 3–9 score given by human tasters, so much of its variation is noise the 11 chemical
measurements cannot explain. R² around 0.5–0.55 is typical for this dataset; `--n-iter 30` searches wider (slower) and can add a little more.

Evaluation highlights (`reports/evaluation_summary.md`):
- All injected problems were caught: target copy → **fail**, noisy target proxy → **fail**, train/test duplicates → **warn**; the clean control passed.
- Bank Marketing's `duration` is a known post-outcome field (UCI note). The statistical scan does **not** flag it; dropping it lowers F1 from 0.65 to 0.46 (15k-row sample). This is a documented limitation: semantic leakage needs domain knowledge, so the UI lets the user exclude columns.
- On pure-noise data, selecting features before cross-validation reports 0.84 accuracy; inside the pipeline it reports 0.55 (truth 0.5). This is why all preprocessing stays inside the Pipeline.
- Same-seed runs are identical; different seeds give RMSE 0.60 to 0.62 with the same winning model.

## Project layout

```
AutoResearch-AI/
├── app.py                  Streamlit interface
├── autoresearch/           the agent (one module per workflow stage)
├── baseline/               conventional hand-written workflow (RQ2)
├── scripts/                download_data.py, run_experiment.py, evaluate.py
├── tests/                  pytest suite
├── data/raw/               downloaded datasets (git-ignored)
├── experiments/            one folder per run (git-ignored)
├── reports/                evaluation outputs
└── docs/                   proposal, project plan, literature review notes
```

## Scope

In scope: supervised tabular classification/regression, a fixed model set, reliability checks, reports.
Out of scope (proposal §5.2): a general AI scientist, deep learning for images/audio/video, automatic paper writing,
unlimited model search.
