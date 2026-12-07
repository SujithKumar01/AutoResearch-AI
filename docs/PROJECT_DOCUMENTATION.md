# AutoResearch AI — Complete Project Documentation

**Design and Evaluation of an Autonomous Data Science Agent for Reliable Machine Learning Experimentation**

| | |
|---|---|
| Programme | Master's capstone project |
| Team | Ruchitha Sidde (24019945), Sujith Kumar Thangella (98816465) |
| Supervisor | Dr. Humera Noor Minhas |
| Project period | 26 October 2026 – final report deadline 4 January 2027 (see the Gantt chart) |
| Code location | `~/Documents/AutoResearch-AI` |
| Language / stack | Python 3.12, pandas, scikit-learn, XGBoost, LightGBM, imbalanced-learn, Streamlit |
| Document date | 6 November 2026 |

This document explains the whole project: what it does, why it is built the way it is, how every part works, how to run
and use it, what results it produces, how it was tested, what was changed during development, and what is still left to do.
Someone who has never seen the code should be able to understand the project from this document alone.

---

## Contents

1. [Summary](#1-summary)
2. [The problem and the research questions](#2-the-problem-and-the-research-questions)
3. [Scope](#3-scope)
4. [Installing and running](#4-installing-and-running)
5. [How the system is organised](#5-how-the-system-is-organised)
6. [Step-by-step: what happens in one run](#6-step-by-step-what-happens-in-one-run)
7. [Column type detection and repair](#7-column-type-detection-and-repair)
8. [Missing values (imputation)](#8-missing-values-imputation)
9. [Models, tuning and performance boosters](#9-models-tuning-and-performance-boosters)
10. [Class imbalance and SMOTE](#10-class-imbalance-and-smote)
11. [Metrics](#11-metrics)
12. [Reliability and reproducibility checks](#12-reliability-and-reproducibility-checks)
13. [How data leakage is prevented](#13-how-data-leakage-is-prevented)
14. [Using the Streamlit app](#14-using-the-streamlit-app)
15. [Using the command line](#15-using-the-command-line)
16. [What each run saves](#16-what-each-run-saves)
17. [Datasets](#17-datasets)
18. [Results](#18-results)
19. [Evaluation against the research questions](#19-evaluation-against-the-research-questions)
20. [Testing](#20-testing)
21. [Speed and performance engineering](#21-speed-and-performance-engineering)
22. [Development history](#22-development-history)
23. [Limitations](#23-limitations)
24. [Remaining work and next steps](#24-remaining-work-and-next-steps)
25. [File-by-file reference](#25-file-by-file-reference)
26. [Glossary](#26-glossary)

---

## 1. Summary

AutoResearch AI is a tool that takes a table of data (a CSV, Excel or Parquet file) and runs a complete,
correct machine-learning experiment on it without the user writing any code.

You give it a dataset and say which column you want to predict. It then:

1. checks the data and repairs badly stored column types (numbers saved as text, 0/1 flags, dates, ID columns);
2. decides whether this is a **classification** problem (predict a category) or a **regression** problem (predict a number);
3. fills in missing values, choosing a suitable method **for each column**;
4. picks a fair metric to judge the models;
5. scans for columns that "give the answer away" (data leakage);
6. trains and tunes up to nine models plus an ensemble, handles class imbalance (including SMOTE), and
   tunes the decision threshold;
7. runs **reliability checks** to confirm the experiment was done correctly, not just that the score is high;
8. compares the models and writes a plain-language report.

The main idea that sets this project apart from ordinary "AutoML" tools is point 7. Most tools focus only on reaching
the highest score. AutoResearch AI also asks: *can this score be trusted?* It checks for leakage, train/test overlap,
overfitting, unstable results, unsuitable metrics and non-reproducible runs, and it says so clearly in the report.

**Headline results**

| Dataset | Task | Before improvements | After improvements |
|---|---|---|---|
| UCI Bank Marketing (41,188 rows) | Will the customer subscribe? | F1 0.624, recall 0.58 | **F1 0.671, recall 0.80** |
| UCI Wine Quality (6,497 rows) | Quality score 3–9 | R² 0.498 | **R² 0.525** |
| IT customer churn (7,043 rows) | Will the customer leave? | F1 0.578 (types wrong) | **F1 0.633** |

The tool caught every problem we deliberately planted in the data (copied target, near-perfect proxy column,
duplicated rows), and identical settings always give identical results.

---

## 2. The problem and the research questions

### 2.1 Why this project

Machine-learning experiments on tables of data are easy to get wrong in ways that make results look better than they
really are. Common mistakes are:

- **Data leakage:** information from the test data, or from the answer itself, slips into training. For example,
  scaling the whole dataset before splitting it, or keeping a column that is only known after the outcome.
- **Choosing the model on the test set**, which makes the test score optimistic.
- **Using accuracy on imbalanced data:** if 89% of customers say "no", a model that always says "no" is 89%
  accurate and useless.
- **Not being able to repeat a result:** different random seeds or hidden steps give different answers.
- **Bad column types:** a 0/1 column treated as a number, or numbers stored as text and thrown away.

Data scientists repeat the same steps by hand for every new dataset, and these mistakes happen often. The project asks
whether an *agent* can run the routine steps automatically **and** check its own work.

### 2.2 Research questions

| RQ | Question | How we answer it |
|---|---|---|
| **RQ1** | How far can the workflow of a tabular ML experiment be automated? | Every run records a timed **trace** of each stage and marks which ran automatically and where the user stepped in. |
| **RQ2** | How does the automated workflow compare with a conventional, hand-written workflow? | `baseline/conventional_workflow.py` vs the agent, on the same data (`scripts/evaluate.py`). |
| **RQ3** | Do the built-in reliability checks reduce leakage and inconsistent evaluation? | Problems are injected on purpose (copied target, proxy column, duplicates) and we check whether they are caught. |
| **RQ4** | How useful are the generated reports to a person? | Planned small user study (not built yet; see §24). |

---

## 3. Scope

**In scope** (proposal §5.1)

- Supervised learning on tabular data: classification (two or more classes) and regression.
- A fixed, controlled set of models with bounded tuning.
- Reliability and reproducibility checks.
- Automatic reports.
- A Streamlit web interface and a command-line interface.

**Out of scope** (proposal §5.2)

- A general "AI scientist" that invents research questions.
- Images, audio, video or deep learning.
- Automatic writing of research papers.
- Unlimited model search.

All decisions the agent makes are **rule-based and deterministic**. There is no large language model making choices.
That is deliberate: every decision can be explained, checked and repeated.

---

## 4. Installing and running

### 4.1 One-time setup

```bash
cd ~/Documents/AutoResearch-AI
uv venv --python 3.12 .venv && uv pip install -r requirements.txt
#   (or: python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt)
source .venv/bin/activate
python scripts/download_data.py        # downloads Bank Marketing and Wine Quality into data/raw/
```

On macOS, XGBoost and LightGBM need the OpenMP library: `brew install libomp`. Without it, those two models are
skipped and everything else still works.

Python 3.12 is used because some libraries do not yet support the newer system Python 3.14.

### 4.2 Start the web app

```bash
streamlit run app.py
# if port 8501 is busy (another app is using it):
streamlit run app.py --server.port 8502
```

Then open http://localhost:8501 (or 8502) in a browser.

### 4.3 Run from the command line

```bash
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y
python scripts/run_experiment.py --data data/raw/winequality-combined.csv --target quality
python scripts/run_experiment.py --data ~/Downloads/IT_customer_churn.csv --target Churn
```

### 4.4 Run the evaluation and tests

```bash
python baseline/conventional_workflow.py   # hand-written comparison workflow (RQ2)
python scripts/evaluate.py                 # RQ2 + RQ3 + consistency  -> reports/evaluation_summary.md
python scripts/imputation_study.py         # missing-value method study -> reports/imputation_study.md
pytest                                     # 17 automated tests
```

### 4.5 How long it takes (10-core laptop)

| Dataset | Full run (tuning + ensemble) | Fast run (`--no-tune`) |
|---|---|---|
| Wine Quality | about 1 minute | about 20 seconds |
| Churn | about 72 seconds | — |
| Bank Marketing | about 4 minutes | about 20–40 seconds |

---

## 5. How the system is organised

### 5.1 The workflow (proposal §6)

```
 Upload dataset
      │
      ▼
 ┌────────────────────┐   repair types, profile columns
 │ 1. Dataset analysis│──────────────────────────────────── profiler.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   classification or regression?
 │ 2. Task detection  │──────────────────────────────────── profiler.detect_task
 └────────────────────┘
      ▼
 ┌────────────────────┐   which columns, which types, which imputation
 │ 3. Preprocessing   │──────────────────────────────────── preprocessing.py, imputation.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   F1 / accuracy / RMSE, with a reason
 │ 4. Metric selection│──────────────────────────────────── evaluation.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   does one column alone give the answer away?
 │ 5. Leakage scan    │──────────────────────────────────── reliability.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   split, CV, tuning, SMOTE, ensemble, threshold, repeats
 │ 6. Experiments     │──────────────────────────────────── runner.py, models.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   ~18 checks: pass / warn / fail
 │ 7. Reliability     │──────────────────────────────────── reliability.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   rank by CV, feature importance
 │ 8. Comparison      │──────────────────────────────────── agent.py, runner.py
 └────────────────────┘
      ▼
 ┌────────────────────┐   Markdown report + JSON files + run folder
 │ 9. Report          │──────────────────────────────────── report.py, tracking.py
 └────────────────────┘
      ▼
   Streamlit app (app.py) or command line (scripts/run_experiment.py)
```

`autoresearch/agent.py` is the conductor. It runs these stages in order, times each one and records a **trace**
(stage name, status, seconds, notes). A stage is marked `user override` whenever the user changed an automatic decision.
The trace is the evidence for RQ1.

### 5.2 Folder layout

```
AutoResearch-AI/
├── app.py                      Streamlit web interface
├── autoresearch/               the agent itself, one module per stage
│   ├── __init__.py             exports ExperimentConfig, AutoResearchAgent, ExperimentOutcome
│   ├── config.py               all experiment settings (saved with every run)
│   ├── data_loader.py          reads CSV / Excel / Parquet / uploads
│   ├── profiler.py             type repair, column profiling, task detection, target suggestion
│   ├── imputation.py           per-column missing-value methods
│   ├── preprocessing.py        feature plan + leak-safe preprocessing pipeline
│   ├── models.py               the model set and tuning ranges
│   ├── evaluation.py           metrics and primary-metric choice
│   ├── runner.py               training, CV, tuning, SMOTE, ensemble, threshold, repeats
│   ├── reliability.py          all reliability and reproducibility checks
│   ├── report.py               builds the Markdown report
│   ├── tracking.py             run folders, dataset fingerprint, environment, optional MLflow
│   └── agent.py                runs all stages and records the trace
├── baseline/conventional_workflow.py   hand-written workflow for comparison (RQ2)
├── scripts/
│   ├── download_data.py        fetches the UCI datasets
│   ├── run_experiment.py       command-line interface
│   ├── evaluate.py             RQ2, RQ3 and consistency evaluation
│   └── imputation_study.py     compares missing-value methods
├── tests/test_pipeline.py      17 automated tests
├── data/raw/                   downloaded datasets (not in git)
├── experiments/                one folder per run (not in git)
├── reports/                    evaluation outputs
├── docs/                       proposal PDF, project plan, literature review, this document
├── requirements.txt, pytest.ini, .gitignore, README.md
```

Roughly 3,500 lines of Python and documentation in total.

---

## 6. Step-by-step: what happens in one run

This section follows one run from start to finish.

### Step 0 — Settings

All settings live in one object, `ExperimentConfig` (`autoresearch/config.py`). The defaults:

| Setting | Default | Meaning |
|---|---|---|
| `target` | (required) | Column to predict |
| `task` | auto | `classification` / `regression`, or detect automatically |
| `random_seed` | 42 | Controls every random step, so runs can be repeated |
| `test_size` | 0.2 | 20% of rows kept aside as the final test set |
| `cv_folds` | 5 | 5-fold cross-validation on the training set |
| `n_repeats` | 3 | 3 extra train/test splits with new seeds, to measure stability |
| `max_rows` | 50,000 | Larger files are sampled (with the seed) |
| `models` | all | Which models to include |
| `drop_columns` | none | Columns the user wants excluded |
| `categorical_columns` / `numeric_columns` | none | User overrides of column type |
| `primary_metric` | auto | The metric used to choose the best model |
| `leakage_scan` | on | Single-column leakage scan |
| `tune` / `n_iter` | on / 15 | Hyperparameter search, 15 settings per model |
| `ensemble` | on | Add an ensemble of the top 3 models |
| `tune_threshold` | on | Tune the decision cut-off (binary classification) |
| `imbalance` | auto | `auto` / `smote` / `class_weight` / `none` |
| `imputation` | auto | Numeric: `auto` / `mean` / `median` / `knn` / `mice` / `model` |
| `cat_imputation` | auto | Categorical: `auto` / `mode` / `missing_category` |
| `imputation_overrides` | none | Per column, e.g. `{"age": "knn"}` |
| `use_mlflow` | off | Also log to MLflow |

The config is saved with every run as `config.json`, so any run can be repeated exactly.

### Step 1 — Dataset analysis

- A **SHA-256 fingerprint** of the data is taken first, so the report proves which exact file was used.
- `prepare_dataframe` repairs column types (see §7) and lists every change it made.
- `profile_dataset` describes each column: type, missing %, number of distinct values, example values, what it will be
  used as, and *why*.
- Rows where the target is missing are removed (and a check reports how many).
- Files bigger than `max_rows` are sampled.

### Step 2 — Task detection

`detect_task` looks at the target column:

- text / categories / yes-no → **classification**
- numbers with many distinct values → **regression**
- whole numbers with few distinct values (e.g. 0/1, 1–5) → classification
- numbers stored as text are parsed first

It reports a confidence level. If the user chose a different task, the trace records `user override`.

### Step 3 — Preprocessing plan

`plan_features` decides, for every column, whether it is **numeric**, **categorical** or **dropped**, and why:

- Dropped: the target itself, ID columns (unique per row), constant columns, free-text columns, and anything the user
  excluded.
- User type overrides ("treat as categorical / numeric") are applied here.

The preprocessing pipeline (`build_preprocessor`) is:

```
numeric columns     → NumericImputer (per-column method) → StandardScaler
categorical columns → CategoricalImputer (mode / "Missing") → OneHotEncoder (max 30 categories,
                                                               rare/unseen values grouped as "infrequent")
```

This pipeline is **not fitted yet**. It is fitted later, separately inside each training fold. That is what makes it
leak-safe (§13).

### Step 4 — Metric selection

See §11. In short: F1 if the classes are imbalanced, accuracy if balanced, RMSE for regression. The reason is written
into the report. The user can override it.

### Step 5 — Leakage scan

Each feature is tested **on its own** with a small decision tree in cross-validation. If one column alone predicts the
target almost perfectly (ROC-AUC or balanced accuracy ≥ 0.97 for classification, R² ≥ 0.95 for regression), the check
**fails** and names the column. A real-world feature is almost never that good alone, so it is usually a copy of the
answer or something recorded after the outcome. The scan uses up to 5,000 rows to stay fast.

### Step 6 — Experiments

`run_experiments` in `runner.py`:

1. **Split** the data 80/20 into train and test (stratified for classification, so both sides have the same class mix).
   The test set is put away and not touched until the very end.
2. For **each model**:
   - Build a pipeline: preprocessing → (optional SMOTE) → model.
   - If tuning is on: randomised search over a bounded range (15 settings, 3-fold CV, on up to 10,000 training rows).
     The search also tries class balancing options when the data is imbalanced (§10).
   - Score the chosen settings with **5-fold cross-validation on the training set**. This CV score is what models
     are compared on.
   - Fit on the full training set and score once on the test set.
   - Repeat the whole thing on 3 extra random splits, to measure how stable the score is.
3. **Ensemble:** combine the 3 best models by CV score (averaging probabilities for classification, predictions for
   regression), and score it the same way.
4. **Pick the best model** by CV score, never by test score.
5. **Decision threshold** (binary classification, metric F1 / accuracy / balanced accuracy): instead of the usual 0.5
   cut-off, find the cut-off that gives the best metric on *out-of-fold* training predictions, then apply it to the test
   set as a new row, e.g. "Random Forest + threshold 0.62".
6. **Same-seed rerun:** the best model is trained again with the same seed and the results are compared, to prove the run
   is reproducible.

### Step 7 — Reliability checks

About 18 checks (§12), each `pass`, `warn`, `fail` or `info`, with a plain message.

### Step 8 — Model comparison

Models are ranked by CV score. Feature importance is calculated for the best model (averaged over ensemble members if the
best is the ensemble). The missing-value decisions actually made inside the best pipeline are collected for the report.

### Step 9 — Report and tracking

`build_report` writes a Markdown report (§16), and `tracking.py` saves `config.json`, `results.json`, `checks.json`
and `report.md` into `experiments/<run_id>/`. A short summary paragraph is built from the results using fixed templates.
No text is invented.

---

## 7. Column type detection and repair

Real files often store types badly. This was found when testing the churn file: `SeniorCitizen` (0/1) was treated as a
number and `TotalCharges` (numbers stored as text with some blanks) was treated as a high-cardinality text column and
effectively lost. `prepare_dataframe` and `infer_column_kind` in `profiler.py` now handle these cases:

| Situation | Example | Decision |
|---|---|---|
| Numbers stored as text, with blanks | `TotalCharges` = `"29.85"`, `" "` | numeric; blanks become missing |
| Currency, thousands separators, percent | `"$1,200"`, `"€5"`, `"15%"` | numeric (strips `, $ € £ ₹ %` and spaces) |
| Missing-value markers | `?`, `N/A`, `null`, `none`, `-`, `--`, `missing`, `#N/A`, empty | missing |
| Numeric column with exactly two values | `SeniorCitizen` 0/1 | categorical (a yes/no flag) |
| Dates stored as text | `"2021-03-04"` | split into `_year`, `_month`, `_day`, `_weekday` (and `_hour` if times exist) |
| Unique value in every row | `customerID` | dropped (identifier) |
| Only one value | | dropped (constant) |
| Long free text | comments | dropped |
| Whole numbers with ≤ 10 levels | `rating` 1–5 | kept numeric (ordered), **flagged** so the user can check |

Rules:

- A text column is converted to numbers only if at least **95%** of its non-missing values parse as numbers.
  Otherwise it is left as text, so a real category column is not damaged.
- A small whole-number column can be a count (keep numeric) or a code such as "region 1–8" (should be categorical).
  The numbers alone can't tell these apart, so the tool keeps it numeric and flags it. The user can switch it with
  **Treat as categorical / Treat as numeric** in the app, or `--categorical` / `--numeric` on the command line.

Every decision comes with a reason, shown in the app's Dataset tab and in the report ("Used as" / "Why").

**Effect on churn:** fixing the types alone raised Logistic Regression F1 from 0.578 to 0.604.

---

## 8. Missing values (imputation)

### 8.1 The methods

| Method | What it does | Good when |
|---|---|---|
| **Mean** | Fills with the column average | Column can't be predicted from others, few gaps, symmetric values |
| **Median** | Fills with the middle value | Same, but values are skewed or have outliers |
| **Mode (most frequent)** | Fills a category with its most common value | Categorical, few gaps |
| **"Missing" category** | Treats blank as its own category | Categorical, many gaps; the blank itself may mean something |
| **KNN** | Copies values from the 5 most similar rows | Column is predictable, the relationship is curved and moderate, data not too large |
| **MICE** | Predicts each gappy column from all others with a linear model, in rounds | Column is predictable with a straight-line relationship |
| **Model-based** | Same chained approach but with tree models (extra trees) | Column is strongly predictable with curves/interactions, or the data is large |

### 8.2 How the tool chooses (`autoresearch/imputation.py`)

For each numeric column with gaps, the tool first measures **how well the other columns can predict it**. It fits a
linear model (RidgeCV) and a small tree model (ExtraTrees) with 3-fold CV on the rows where the column is present (up to
2,000 rows), and records their R² scores. Then:

| Column situation | Method chosen |
|---|---|
| Not predictable (best R² < 0.2), < 5% gaps, symmetric | **Mean** |
| Not predictable, < 5% gaps, skewed | **Median** |
| Not predictable, ≥ 5% gaps | **Median** + "was missing" flag |
| Predictable, tree model not clearly better than linear (gap < 0.1) | **MICE** |
| Predictable, non-linear, moderate (R² < 0.6), ≤ 20,000 rows | **KNN** |
| Predictable, non-linear and strong, or > 20,000 rows | **Model-based** |
| Categorical, < 5% gaps | **Mode** |
| Categorical, ≥ 5% gaps | **"Missing" category** |

In addition, every numeric column with **≥ 5% gaps** gets an extra 0/1 feature `<column>_was_missing`. The fact that a
value is blank can itself predict the outcome (for example, a customer who didn't give their income).

**Important:** all of this happens inside the pipeline's `fit` step, so the choice and the fill values come from
training data only. The test set never influences them.

The user can force one method for all numeric or all categorical columns, or set a method per column (app sidebar →
**Missing values**, or `--impute`, `--cat-impute`, `--impute-col COL=METHOD`).

### 8.3 Why "predictability first" and not just "few gaps → mean"

The first version used the common textbook rule (low missing rate → mean/median). We tested it with
`scripts/imputation_study.py`: we took the complete Wine Quality data, removed values on purpose so the true values are
known, and scored every method.

The textbook rule was clearly wrong here. `pH` had only 2% gaps, yet MICE filled it with error 0.64 compared with 1.40
for the mean, because pH can be predicted from several other columns together. We changed the rule to test
predictability first, and the average error of "auto" fell from 0.87 to 0.64.

Results (error = RMSE of filled values ÷ column standard deviation; 1.0 is about as good as guessing the average):

| Column | Missing | mean | median | KNN | MICE | model | auto | auto chose |
|---|---|---|---|---|---|---|---|---|
| citric acid | 11% | 0.98 | 0.97 | **0.66** | 0.74 | 0.67 | 0.74 | MICE |
| residual sugar | 3% | 0.98 | 1.14 | 0.49 | **0.43** | 0.57 | 0.57 | model |
| chlorides | 12% | 0.87 | 0.91 | **0.56** | 0.75 | 0.60 | 0.56 | KNN |
| free sulfur dioxide | 16% | 0.98 | 0.98 | 0.63 | 0.68 | **0.60** | 0.68 | MICE |
| density | 20% | 0.98 | 0.98 | 0.28 | 0.27 | **0.25** | 0.27 | MICE |
| pH | 2% | 1.40 | 1.41 | 0.67 | **0.64** | 0.75 | 0.67 | KNN |
| sulphates (not at random) | 47% | 1.24 | 1.33 | 1.00 | 0.99 | **0.98** | 0.99 | MICE |
| **Average** | | 1.06 | 1.10 | 0.61 | 0.64 | 0.63 | 0.64 | |

Final model quality after imputation (Random Forest test R²): 0.432 (median) to 0.443 (KNN), compared with 0.499 on
the complete data.

**What this shows**

- When a column can be predicted from others, prediction-based methods (KNN / MICE / model) are far more accurate than
  mean/median, even with only 2–3% gaps.
- KNN, MICE and model-based are close to each other; which wins depends on the column.
- "Auto" avoids the big mistake and stays close to the best single method.
- A column that is missing *for a reason* (high sulphate values blanked more often) can't be recovered by any method
  (error ≈ 1.0). The "was missing" flag is what keeps that information.
- Losing the data costs more than the choice of method (R² 0.499 → about 0.44).

**On the churn file:** `TotalCharges` has 11 blank values. The tool chose model-based imputation, because the column is
almost exactly tenure × monthly charges and a tree model rebuilds it almost perfectly (R² ≈ 1.00).

---

## 9. Models, tuning and performance boosters

### 9.1 The model set (`autoresearch/models.py`)

| Classification | Regression |
|---|---|
| Baseline (always predicts the most frequent class) | Baseline (always predicts the mean) |
| Logistic Regression | Linear Regression, Ridge Regression |
| Decision Tree | Decision Tree |
| Random Forest (300 trees) | Random Forest (300 trees) |
| Extra Trees (300 trees) | Extra Trees (300 trees) |
| Hist Gradient Boosting | Hist Gradient Boosting |
| XGBoost (if installed) | XGBoost (if installed) |
| LightGBM (if installed) | LightGBM (if installed) |
| Ensemble of the top 3 | Ensemble of the top 3 |

The **dummy baseline** is always included, even if the user deselects it. Every model must beat "no skill", and a
reliability check confirms it.

### 9.2 Hyperparameter tuning

Each model has a fixed, documented search range (to follow the proposal's "controlled search" rule):

| Model | Settings searched |
|---|---|
| Logistic Regression | `C` 0.001–100 (log scale), class weight |
| Ridge | `alpha` 0.001–1000 (log scale) |
| Decision Tree | depth 3–16 or none, min leaf size 1–50, class weight |
| Random Forest / Extra Trees | depth 8–24 or none, min leaf 1–8, features per split (sqrt, 30%, 50%), 200–300 trees, class weight |
| Hist Gradient Boosting | learning rate 0.02–0.2, 200–700 rounds, 15–63 leaves, min leaf 10–50, L2 0–1, class weight |
| XGBoost | learning rate, 200–700 trees, row/column sampling, L2, depth 3–10, min child weight |
| LightGBM | as XGBoost plus 15–127 leaves, min child samples, class weight |

Randomised search tries 15 settings per model with 3-fold CV. For speed it uses at most 10,000 training rows; the final
model is then fitted on all training rows.

### 9.3 Ensemble

A soft-voting ensemble (classification: averaged probabilities) or averaging regressor of the three best models by CV.
It is often the most stable model and won on Wine Quality.

### 9.4 Decision-threshold tuning

A classifier gives a probability; the default rule is "yes if above 0.5". On imbalanced data a lower or different
cut-off often gives a much better F1 or recall. The tool:

1. gets out-of-fold probabilities on the training set (`cross_val_predict`);
2. tries cut-offs and picks the one that maximises the primary metric;
3. wraps the best model with that fixed cut-off and tests it once.

On Bank Marketing this raised recall from 0.58 to 0.80 (threshold 0.62 on a balanced Random Forest).

**Trade-off:** you cannot raise accuracy, precision and recall all at the same time. Catching more "yes" cases (higher
recall) also flags more false alarms (lower precision). The tool optimises the **primary metric** you choose:
F1 balances the two, `recall` favours catching positives, `accuracy` favours overall correctness.

---

## 10. Class imbalance and SMOTE

A dataset is treated as **imbalanced** when the smallest class is less than **35%** of rows (churn is 26%, Bank
Marketing is 11%).

| `imbalance` setting | What happens |
|---|---|
| `auto` (default) | For each model, tuning tries no balancing, class weights (`balanced`) and SMOTE, and CV picks the best |
| `smote` | Always use SMOTE |
| `class_weight` | Always weight the minority class more |
| `none` | No balancing |

**SMOTE** creates synthetic minority-class rows by mixing nearby real minority rows. It runs inside an
imbalanced-learn pipeline, **after** the split and only on training folds. Validation and test rows are always real.
Oversampling before splitting is a well-known source of inflated scores, and a reliability check (`check_resampling`)
confirms this did not happen. The number of neighbours is reduced automatically when the minority class is very small.

Churn F1 with each option: none 0.625, class weights 0.627, auto 0.630–0.633, SMOTE 0.635.

---

## 11. Metrics

| Task | Metrics reported |
|---|---|
| Classification | accuracy, balanced accuracy, precision, recall, F1, ROC-AUC (macro-averaged when there are more than 2 classes) |
| Regression | MAE, RMSE, R² |

The **primary metric** (used to pick the best model) is chosen automatically:

| Situation | Primary metric | Reason given |
|---|---|---|
| Regression | RMSE | In the target's own units and punishes large errors |
| Classification, minority class < 35% | F1 | Accuracy is misleading when classes are imbalanced |
| Classification, balanced | Accuracy | A fair summary when classes are balanced |

The user can choose any metric instead (e.g. `--metric recall`).

---

## 12. Reliability and reproducibility checks

All checks are in `autoresearch/reliability.py`. Each returns a status and a plain-language message.

| # | Check | Category | What it catches | Rule |
|---|---|---|---|---|
| 1 | Target excluded from features | Leakage | Target used as an input | fail if present |
| 2 | Missing target values | Data quality | Rows without an answer | reports how many were removed |
| 3 | Dropped columns | Leakage | IDs / constants / free text kept by mistake | lists what was dropped and why |
| 4 | Dataset size | Data quality | Too few rows | warn if < 200 rows or < 10 rows per feature |
| 5 | Class balance | Data quality | Imbalanced classes | warn if minority < 35% |
| 6 | Single-feature leakage scan | Leakage | A column that alone gives the answer away | fail if AUC / balanced acc ≥ 0.97 or R² ≥ 0.95 |
| 7 | Train/test separation | Leakage | Same rows in train and test | fail on overlap |
| 8 | Stratification | Evaluation | Unrepresentative test set | warn if class shares differ by ≥ 2 points |
| 9 | Duplicate rows across split | Leakage | Identical records on both sides | warn if > 1% of test rows |
| 10 | Leak-safe preprocessing | Leakage | Scaler/encoder fitted on all data | pass only if preprocessing is inside the pipeline |
| 11 | Selection on training data | Evaluation | Tuning, ensemble or threshold chosen using test data | confirms all were chosen by CV |
| 12 | Resampling inside CV | Leakage | SMOTE applied before the split | confirms it ran on training folds only |
| 13 | Metric suits the task | Evaluation | Accuracy on imbalanced data | warn |
| 14 | Beats the baseline | Evaluation | Model learned nothing useful | warn if < 5% better than dummy |
| 15 | Overfitting | Evaluation | Large train vs test gap | warn if gap > 15% |
| 16 | CV agrees with test | Evaluation | Lucky / unlucky test split | warn if outside max(3 × CV std, 2%) |
| 17 | Same-seed reproducibility | Reproducibility | Hidden randomness | rerun must match (within 1e-9) |
| 18 | Stability across splits | Reproducibility | Result depends on one split | warn if variation across repeats ≥ 5% |

If any check fails, the summary says "Reliability problems found… treat these results with caution".

---

## 13. How data leakage is prevented

These design rules run through the whole code:

1. **All preprocessing lives inside the scikit-learn Pipeline.** Imputation, scaling, encoding and SMOTE are fitted
   separately inside each CV training fold, never on the full dataset.
2. **The test set is used exactly once**, at the end. Model choice, tuning, the ensemble's members and the decision
   threshold are all chosen with cross-validation on the training set.
3. **SMOTE only creates rows from training folds.**
4. **Imputation decisions are made in `fit`**, so which method is used and what values are filled come from training
   data only.
5. **Seeds everywhere**, so the same settings give the same answer, and a check proves it.

Why it matters (from `scripts/evaluate.py`): on pure random noise, where the true accuracy is 50%, selecting features
before cross-validation reports **84%** accuracy. Doing the same selection inside the pipeline reports **55%**. The
leaky way invents a result that does not exist.

---

## 14. Using the Streamlit app

Start it with `streamlit run app.py` (add `--server.port 8502` if 8501 is busy).

### Sidebar

1. **Dataset:** upload a CSV / TSV / Excel / Parquet file, or pick a sample (Bank Marketing, Wine Quality). The CSV
   separator is detected automatically.
2. **Target column:** a likely target is suggested automatically; change it if needed.
3. **Task:** auto, classification or regression.
4. **Experiment settings** (expander): models, primary metric, columns to exclude, treat as categorical / numeric,
   seed, test share, CV folds, repeated splits, max rows, leakage scan on/off, tuning on/off and number of settings,
   ensemble on/off, imbalance handling, threshold tuning.
5. **Missing values** (expander, shows how many columns have gaps): one method for all numeric columns, one for all
   categorical columns, and a table where you can choose a method per column.
6. **▶ Run AutoResearch** button. A progress bar shows the current stage.

### Result tabs

| Tab | Shows |
|---|---|
| **Dataset** | Type repairs made, and every column with its type, missing %, "Used as" and "Why" |
| **Preprocessing** | Preprocessing steps, and the missing-value method chosen for each column with its reason |
| **Results** | Model table (CV mean ± std, test metrics, stability), charts, confusion matrix or predicted-vs-actual, feature importance, tuned settings |
| **Reliability** | Every check with pass / warn / fail and its message |
| **Agent trace** | Each stage, how long it took, automatic or user override (RQ1) |
| **Report** | Full Markdown report, downloadable |

---

## 15. Using the command line

`scripts/run_experiment.py` options:

| Option | Meaning |
|---|---|
| `--data PATH` | Dataset file (required) |
| `--target COL` | Column to predict |
| `--task classification\|regression` | Force the task |
| `--config PATH` | Re-use a saved `config.json` (exact re-run) |
| `--seed N`, `--cv-folds N`, `--repeats N`, `--max-rows N` | Experiment settings |
| `--drop COL ...` | Exclude columns |
| `--models NAME ...` | Only these models |
| `--metric NAME` | Primary metric (`f1`, `recall`, `accuracy`, `rmse`, `r2`, …) |
| `--no-tune`, `--n-iter N` | Turn tuning off / change number of settings |
| `--no-ensemble`, `--no-threshold` | Turn boosters off |
| `--imbalance auto\|smote\|class_weight\|none` | Class imbalance handling |
| `--categorical COL ...`, `--numeric COL ...` | Column type overrides |
| `--impute METHOD`, `--cat-impute METHOD` | One imputation method for all columns |
| `--impute-col COL=METHOD ...` | Imputation method per column |
| `--mlflow` | Also log to MLflow |

Examples:

```bash
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y --drop duration
python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y --metric recall
python scripts/run_experiment.py --data ~/Downloads/IT_customer_churn.csv --target Churn --imbalance smote
python scripts/run_experiment.py --data mydata.csv --target price --impute-col age=knn city=missing_category
python scripts/run_experiment.py --config experiments/<run_id>/config.json --data <same file>
```

---

## 16. What each run saves

Each run creates `experiments/<run_id>/`:

| File | Contents |
|---|---|
| `config.json` | Every setting used (re-run with `--config`) |
| `results.json` | Profile, task, plan, all model results, checks, trace, environment, fingerprint |
| `checks.json` | Reliability check results |
| `report.md` | The human-readable report |

The **report** contains: summary; dataset overview and type repairs; column table (used as / why); task and metric with
reasons; preprocessing steps and the missing-values table; experiment setup (tuning, ensemble, threshold, imbalance,
missing values); results table; best model's tuned settings; feature importance; reliability checks; agent trace;
reproducibility details (seed, dataset SHA-256, Python and package versions); and limitations.

---

## 17. Datasets

| Dataset | Source | Rows | Target | Notes |
|---|---|---|---|---|
| Bank Marketing | UCI (`bank-additional-full.csv`) | 41,188 | `y` (subscribed yes/no) | 11% "yes"; `duration` is only known after the call (a semantic leak) |
| Wine Quality | UCI (red + white combined, `wine_type` column added) | 6,497 | `quality` (3–9) | Human taste scores, noisy |
| IT customer churn | User's file `~/Downloads/IT_customer_churn.csv` | 7,043 | `Churn` | 26% churn; type problems (`SeniorCitizen`, `TotalCharges`) |

`scripts/download_data.py` downloads the two UCI datasets into `data/raw/`.

---

## 18. Results

All with seed 42, 5-fold CV and a held-out 20% test set.

### 18.1 Bank Marketing (classification)

| Version | Best model | F1 | Recall | Precision | Balanced acc. | Accuracy | ROC-AUC |
|---|---|---|---|---|---|---|---|
| Before (default settings) | XGBoost | 0.624 | 0.58 | 0.68 | 0.77 | 0.921 | 0.955 |
| After (tuned + threshold) | Random Forest + threshold 0.62 | **0.671** | **0.80** | 0.58 | **0.86** | 0.912 | 0.953 |

The tuned model catches 80% of the customers who subscribe instead of 58%, at the cost of more false alarms. Accuracy
barely moves, because 89% of customers say no anyway.

### 18.2 Wine Quality (regression)

| Version | Best model | R² | RMSE | MAE |
|---|---|---|---|---|
| Before (default settings) | Random Forest | 0.498 | 0.609 | 0.436 |
| After (tuned + ensemble) | Ensemble (Extra Trees, LightGBM, Random Forest) | **0.525** | **0.592** | **0.427** |

Wine quality is a human taste score, so a lot of its variation can't be explained by the 11 chemical measurements.
R² around 0.5–0.55 is typical for this dataset in published work.

### 18.3 IT customer churn (classification)

| Change | F1 |
|---|---|
| Original type detection (Logistic Regression) | 0.578 |
| After type repair (Logistic Regression) | 0.604 |
| Full run, no balancing | 0.625 |
| Full run, auto balancing | 0.630–0.633 |
| Full run, SMOTE forced | 0.635 |

ROC-AUC is about 0.844. A full run takes about 72 seconds.

---

## 19. Evaluation against the research questions

Generated by `scripts/evaluate.py` → `reports/evaluation_summary.md`.

### RQ1 — How much is automated?

On a normal run all 9 stages run automatically. The only required input is the target column, and even that is
suggested. The user *may* step in at: target choice, task, excluded columns, type overrides, metric, imputation and
imbalance settings. Each intervention is marked `user override` in the trace, so the share of automatic stages can be
measured per run.

### RQ2 — Automated vs conventional workflow

The conventional workflow (`baseline/conventional_workflow.py`) is what a typical student notebook does: one split,
simple imputation and encoding, three models with default settings.

| Dataset | Conventional best | AutoResearch best |
|---|---|---|
| Bank Marketing (F1) | Random Forest 0.578 | Random Forest + threshold **0.671** |
| Wine Quality (R²) | Random Forest 0.502 | Ensemble **0.525** |

AutoResearch is better on score. More importantly, it also gives CV estimates, stability across splits, a baseline
comparison and reliability checks, none of which the conventional workflow has.

### RQ3 — Do the checks catch problems?

| Injected problem | Expected | Result |
|---|---|---|
| Exact copy of the target added as a column (Bank) | fail | **fail**: `leak_copy` (ROC-AUC 1.000) |
| Noisy proxy of the target (Wine) | fail | **fail**: `leak_proxy` (R² 1.000) |
| 36.7% of test rows duplicated in train (Bank) | warn | **warn** |
| Clean data (control) | pass | **pass** (strongest single feature `alcohol`, R² 0.20) |

**Known limitation:** Bank Marketing's `duration` (call length, only known after the call ends) is *not* flagged by
the statistical scan. With it, F1 is 0.65; without it, 0.46 (on a 15,000-row sample). A statistical test can't know
*when* a value was recorded, so the user must exclude such columns. The app makes this easy.

### Consistency

- Same seed, two runs: **identical** (within 1e-9).
- Different seeds: RMSE 0.601–0.620, same winning model (Random Forest) every time.

---

## 20. Testing

`pytest` runs 17 tests in `tests/test_pipeline.py`. All pass.

| Test | Checks that… |
|---|---|
| `test_task_detection` | classification vs regression is detected correctly |
| `test_column_kinds` | columns get the right type and reason |
| `test_type_repairs` | numbers-as-text, missing markers, 0/1 flags and dates are repaired |
| `test_suggest_target` | a sensible target is suggested |
| `test_classification_end_to_end` | a full classification run works and writes a report |
| `test_regression_end_to_end` | a full regression run works |
| `test_leakage_detected` | a leaking column makes the scan fail |
| `test_user_drop_and_id_column` | user-excluded and ID columns are removed |
| `test_same_config_same_results` | the same config gives the same numbers |
| `test_boosters_add_ensemble_and_threshold` | ensemble and threshold rows appear |
| `test_boosters_can_be_switched_off` | they disappear when turned off |
| `test_smote_forced` | SMOTE is used when forced |
| `test_smote_auto_is_compared` | auto mode compares balancing options |
| `test_type_overrides` | user type overrides are applied |
| `test_imputation_choices_follow_column_situation` | each column situation gets the expected method |
| `test_categorical_imputation_and_overrides` | mode / "Missing" category and overrides work |
| `test_imputation_end_to_end_reported` | imputation decisions appear in the report |

The app was also smoke-tested by running it on Bank Marketing (SMOTE + type override), Wine Quality (forced KNN) and the
churn file, with no errors.

---

## 21. Speed and performance engineering

The first full runs were slow (Wine 3.7 minutes, Bank over 10 minutes). The causes and fixes:

| Problem | Fix | Effect |
|---|---|---|
| Too many threads fighting each other: every model used all cores *and* CV ran folds in parallel | Models run single-threaded; parallelism moved to the outer loops (CV folds, search, repeats); OpenMP limited to 1 thread | Wine 3.7 min → 59 s |
| LightGBM / HistGB multithreaded were 5–15× slower on this Mac | Same as above | |
| Forest tuning on 33,000 rows was slow | Tuning uses at most 10,000 rows; forest grid trimmed | Bank > 10 min → about 4 min |
| Preprocessing refitted many times | Fitted preprocessing cached with `joblib.Memory` (temporary folder, deleted after the run) | Faster search |
| Imputation predictability test | Limited to 2,000 rows | Negligible cost |

Single model fits outside CV (forests) still use all cores.

---

## 22. Development history

What was done, in order, during this phase:

### Stage 1 — Project created from the proposal

- Read the proposal PDF and created the project in `~/Documents/AutoResearch-AI`.
- Built the full workflow: data loader, profiler, task detection, leak-safe preprocessing, the model set,
  experiment runner (CV + test + repeats), metrics, reliability checks, report, tracking, agent with trace.
- Streamlit app and command-line script.
- `download_data.py` for the UCI datasets; the conventional baseline workflow; `evaluate.py` for RQ2/RQ3/consistency.
- Tests, README, project plan and literature review notes in `docs/`; the proposal copied into `docs/`.
- Fixed a flaky same-seed test: last-digit float differences from multithreading are now compared with a 1e-9
  tolerance.

### Stage 2 — Explained how to run each script

A full usage guide was written (now included in this document and the README).

### Stage 3 — Started the web app

Ran on port 8502 because 8501 is used by another app on this machine.

### Stage 4 — Improving accuracy, recall, F1 and R²

- Added Extra Trees, LightGBM and Ridge Regression.
- Added bounded hyperparameter tuning, a top-3 ensemble and decision-threshold tuning, all chosen on training data.
- Added a reliability check that confirms all of these were chosen on training data.
- Fixed slow runs (§21).
- Results: Bank F1 0.624 → 0.671 and recall 0.58 → 0.80; Wine R² 0.498 → 0.525.

### Stage 5 — SMOTE and better column type detection

Triggered by the churn file, where `SeniorCitizen` was wrongly treated as numeric.

- Added the type-repair pass (§7) with a reason for every column.
- Added user type overrides in the app and CLI.
- Added SMOTE and class weights, with `auto` letting CV choose (§10), and the resampling check.
- Set the imbalance threshold at 35% so churn-like data (26%) counts as imbalanced.
- Results: churn F1 0.578 → 0.633.

### Stage 6 — Per-column missing-value methods

- Added `imputation.py` with mean, median, mode, "Missing" category, KNN, MICE and model-based imputation,
  chosen per column (§8).
- The first rule ("few gaps → mean/median") was tested and found weak, so it was replaced with the predictability test
  (average error 0.87 → 0.64).
- Added the imputation study script and report, app controls, CLI flags, report sections and 3 new tests (17 in total).

### Problems met and fixed along the way

| Problem | Fix |
|---|---|
| Same-seed test failed on the last decimal digits | Compare with a 1e-9 tolerance |
| Port 8501 already in use | Use port 8502 |
| Runs too slow (thread oversubscription) | Single-threaded models, parallel outer loops |
| Bank tuning too slow | 10,000-row tuning sample, smaller forest grid |
| `SeniorCitizen` numeric, `TotalCharges` text | Type-repair pass |
| Override logic in `plan_features` hard to follow | Rewritten |
| pandas deprecation warning for `dt.dayofweek` | Switched to `dt.day_of_week` |
| Textbook imputation rule chose mean for predictable columns | Predictability-based rule |
| Misleading sentence in the imputation study (mixed two models' R²) | Corrected to Random Forest only |

---

## 23. Limitations

- **Semantic leakage can't be detected statistically.** A column recorded after the outcome (like `duration`) looks
  like a strong normal feature. The user must exclude it; the report reminds them.
- **Small whole-number columns are ambiguous** (count vs code). They are kept numeric and flagged for the user to check.
- **Missing-not-at-random data** can't be recovered by any imputation method; the "was missing" flag only partly helps.
- **Fixed model set and bounded search.** This is by design (proposal scope), so a heavily tuned specialist model may
  score a little higher.
- **Tuning on large datasets uses a 10,000-row sample** for speed; the final model uses all training rows.
- **Datasets over 50,000 rows are sampled** by default (`max_rows`).
- **Tabular supervised learning only:** no text, images, time-series forecasting or clustering.
- **No user study yet** for RQ4.
- The decision threshold is tuned for binary classification only.

---

## 24. Remaining work and next steps

Mapped to the project plan (`docs/project_plan.md`):

| Period | Dates | Work | Status |
|---|---|---|---|
| P1 | 12 Oct – 25 Oct | Proposal, scope, datasets, literature search | done |
| P2 | 26 Oct – 8 Nov | Architecture, repo, prototype | done (working system built, ahead of plan) |
| P3 | 9 Nov – 22 Nov | Core build; literature review draft | core build done; **literature review to write** |
| P4 | 23 Nov – 6 Dec | Streamlit UI, report, tracking | done; polish as feedback arrives |
| P5 | 7 Dec – 20 Dec | Reliability checks, leakage experiments, repeated runs | done; can add more datasets |
| P6 | 21 Dec – 3 Jan | RQ2 comparison, **RQ4 user study** | RQ2 done; **RQ4 to do** |
| P7 | 4 Jan – 18 Jan | Final report, presentation, demo video, clean-up | to do |

**To do**

1. **RQ4 user study:** for example, 5–10 classmates answer questions about a model using (a) the AutoResearch report
   and (b) raw notebook output; measure time, correct answers and a short rating survey.
2. **Literature review** write-up (notes are in `docs/literature_review.md`).
3. **More test datasets:** check type detection and imputation on more real files (the user is testing random datasets).
4. **Decide open questions:** report Bank Marketing with and without `duration` (recommended: "without" as the
   realistic setting); Wine red / white / combined.
5. Optional: confirm SMOTE together with tuning on Bank Marketing; an optional LLM explanation layer (advisory only,
   all decisions stay rule-based, proposal §16).
6. Commit the code to git (the repository is initialised but nothing is committed yet).
7. Final report, slides and demo video.

---

## 25. File-by-file reference

| File | What it contains | Main functions / classes |
|---|---|---|
| `app.py` | Streamlit interface | sidebar settings, Missing values editor, six result tabs |
| `autoresearch/config.py` | All settings | `ExperimentConfig` |
| `autoresearch/data_loader.py` | Reading files | `load_dataset(path)`, `load_uploaded(name, bytes)` |
| `autoresearch/profiler.py` | Type repair and profiling | `prepare_dataframe`, `infer_column_kind`, `profile_dataset`, `suggest_target`, `detect_task` |
| `autoresearch/imputation.py` | Missing values | `predictability`, `choose_numeric_method`, `choose_categorical_method`, `NumericImputer`, `CategoricalImputer` |
| `autoresearch/preprocessing.py` | Feature plan and pipeline | `FeaturePlan`, `plan_features`, `build_preprocessor`, `describe_preprocessing`, `imputation_summary` |
| `autoresearch/models.py` | Models and tuning ranges | `get_models`, `search_space`, `available_model_names` |
| `autoresearch/evaluation.py` | Metrics | `choose_primary_metric`, `compute_metrics`, `sklearn_scorer`, `minority_share` |
| `autoresearch/runner.py` | Training engine | `run_experiments`, `make_pipeline`, `make_smote`, `feature_importance`, `ModelResult`, `RunOutput` |
| `autoresearch/reliability.py` | Checks | `scan_single_feature_leakage` and the `check_*` functions |
| `autoresearch/report.py` | Report | `build_report` |
| `autoresearch/tracking.py` | Run folders | `ExperimentTracker`, `dataset_fingerprint`, `environment_info`, `log_to_mlflow` |
| `autoresearch/agent.py` | Orchestrator | `AutoResearchAgent.run`, `ExperimentOutcome`, `summarise` |
| `baseline/conventional_workflow.py` | Hand-written comparison workflow | |
| `scripts/download_data.py` | Downloads UCI data | |
| `scripts/run_experiment.py` | CLI | |
| `scripts/evaluate.py` | RQ2, RQ3, consistency | writes `reports/evaluation_summary.md` / `.json` |
| `scripts/imputation_study.py` | Imputation comparison | writes `reports/imputation_study.md` |
| `tests/test_pipeline.py` | 17 tests | |
| `README.md` | Short project overview | |
| `docs/project_plan.md` | Timeline, RQ evidence, open decisions | |
| `docs/literature_review.md` | Literature notes | |
| `docs/AutoResearch_AI_Proposal_Working_Document.pdf` | Original proposal | |

Using the agent from your own Python code:

```python
from autoresearch import AutoResearchAgent, ExperimentConfig
from autoresearch.data_loader import load_dataset

df = load_dataset("data/raw/winequality-combined.csv")
outcome = AutoResearchAgent(ExperimentConfig(target="quality", dataset_name="wine")).run(df)
print(outcome.summary)
print(outcome.best_model)
print(outcome.report_markdown)
```

---

## 26. Glossary

| Term | Meaning |
|---|---|
| **Classification** | Predicting a category (yes/no, churn/stay) |
| **Regression** | Predicting a number (price, quality score) |
| **Target** | The column being predicted |
| **Feature** | An input column used to make the prediction |
| **Train / test split** | Training data is used to build the model; the test data is kept aside to judge it once at the end |
| **Cross-validation (CV)** | Splitting the training data into k parts, training on k−1 and scoring on the remaining one, k times; gives an average and a spread |
| **Out-of-fold predictions** | Predictions for each training row made by a model that did not see that row |
| **Data leakage** | Information the model shouldn't have (test data, or the answer itself) getting into training, making scores look too good |
| **Semantic leakage** | A column recorded after the outcome (e.g. call duration) |
| **Pipeline** | A chain of steps (impute → scale → encode → model) fitted together, so each step only learns from training data |
| **Imputation** | Filling in missing values |
| **MICE** | Multivariate Imputation by Chained Equations: predicts each gappy column from the others, in rounds |
| **KNN imputation** | Fills a gap using the values of the most similar rows |
| **One-hot encoding** | Turning a category column into 0/1 columns, one per category |
| **Standard scaling** | Rescaling numbers to mean 0 and standard deviation 1 |
| **Imbalanced classes** | One class much rarer than the other (11% "yes") |
| **SMOTE** | Synthetic Minority Over-sampling Technique: creates new minority rows between existing ones |
| **Class weights** | Making mistakes on the rare class count more during training |
| **Hyperparameters** | Model settings chosen before training (tree depth, learning rate) |
| **Randomised search** | Trying a fixed number of random settings from a range and keeping the best by CV |
| **Ensemble** | Combining several models' predictions |
| **Decision threshold** | The probability above which a classifier says "yes" (default 0.5) |
| **Accuracy** | Share of correct predictions |
| **Precision** | Of the cases predicted "yes", how many really are |
| **Recall** | Of the real "yes" cases, how many were found |
| **F1** | Balance of precision and recall (harmonic mean) |
| **Balanced accuracy** | Average recall across classes; fair under imbalance |
| **ROC-AUC** | How well the model ranks positives above negatives (0.5 = random, 1.0 = perfect) |
| **RMSE / MAE** | Average prediction error in the target's units (RMSE punishes big errors more) |
| **R²** | Share of the target's variation explained by the model (1.0 = perfect, 0 = no better than the average) |
| **Baseline (dummy)** | A model that ignores the inputs; every real model must beat it |
| **Seed** | A number that fixes all random choices so a run can be repeated |
| **SHA-256 fingerprint** | A unique code computed from the data file, proving which file was used |
