"""AutoResearch AI: Streamlit interface.

Run with:  streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from autoresearch import AutoResearchAgent, ExperimentConfig
from autoresearch.config import DATA_DIR
from autoresearch.data_loader import load_dataset, load_uploaded
from autoresearch.evaluation import CLASSIFICATION_METRICS, HIGHER_IS_BETTER, REGRESSION_METRICS
from autoresearch.models import available_model_names
from autoresearch.imputation import CATEGORICAL_METHODS, METHOD_LABELS, NUMERIC_METHODS
from autoresearch.profiler import detect_task, prepare_dataframe, suggest_target

st.set_page_config(page_title="AutoResearch AI", page_icon="🔬", layout="wide")

STATUS_BADGE = {"pass": "✅ Pass", "warn": "⚠️ Warn", "fail": "❌ Fail", "info": "ℹ️ Info"}
SAMPLES = {
    "Bank Marketing (classification)": (DATA_DIR / "raw" / "bank-additional-full.csv", "y"),
    "Wine Quality (regression)": (DATA_DIR / "raw" / "winequality-combined.csv", "quality"),
}


# ------------------------------------------------------------------ sidebar: data + settings
st.sidebar.title("🔬 AutoResearch AI")
st.sidebar.caption("Autonomous, reliability-checked ML experiments for tabular data.")

source = st.sidebar.radio("Dataset", ["Upload a file", *SAMPLES.keys()])
df, dataset_name, default_target = None, None, None
if source == "Upload a file":
    upload = st.sidebar.file_uploader("CSV, Excel or Parquet", type=["csv", "txt", "tsv", "xlsx", "xls", "parquet"])
    if upload is not None:
        df = load_uploaded(upload.name, upload.getvalue())
        dataset_name = Path(upload.name).stem
else:
    path, default_target = SAMPLES[source]
    if path.exists():
        df = load_dataset(path)
        dataset_name = path.stem
    else:
        st.sidebar.error("Sample data not downloaded yet. Run `python scripts/download_data.py`.")

if df is None:
    st.title("AutoResearch AI")
    st.markdown(
        """
Upload a tabular dataset (or pick a sample) in the sidebar. AutoResearch AI will:

1. analyse the columns and data quality
2. detect whether the task is **classification** or **regression**
3. build a leak-safe preprocessing pipeline
4. train a controlled set of models with cross-validation
5. run **reliability and reproducibility checks**
6. compare models and write an experiment report
"""
    )
    st.stop()

columns = [str(c) for c in df.columns]
suggested = default_target or suggest_target(df)
target = st.sidebar.selectbox("Target column", columns, index=columns.index(suggested) if suggested in columns else len(columns) - 1)
detected = detect_task(df[target])
task_choice = st.sidebar.selectbox(
    "Task", [f"Auto ({detected.task})", "classification", "regression"],
    help=detected.reason,
)
task = None if task_choice.startswith("Auto") else task_choice
effective_task = task or detected.task

with st.sidebar.expander("Experiment settings"):
    model_options = available_model_names(effective_task)
    models = st.multiselect("Models", model_options, default=model_options)
    metric_options = ["auto"] + (CLASSIFICATION_METRICS if effective_task == "classification" else REGRESSION_METRICS)
    metric = st.selectbox("Primary metric", metric_options)
    drop = st.multiselect("Columns to exclude", [c for c in columns if c != target],
                          help="e.g. fields only known after the outcome (Bank Marketing: `duration`).")
    force_cat = st.multiselect("Treat as categorical", [c for c in columns if c != target],
                               help="Override detection, e.g. numeric codes like region 1–8.")
    force_num = st.multiselect("Treat as numeric", [c for c in columns if c != target and c not in force_cat])
    seed = st.number_input("Random seed", value=42, step=1)
    test_size = st.slider("Test set share", 0.1, 0.4, 0.2, 0.05)
    cv_folds = st.slider("Cross-validation folds", 3, 10, 5)
    n_repeats = st.slider("Repeated splits (stability)", 0, 10, 3)
    max_rows = st.number_input("Max rows (sampled above this)", value=50_000, step=5_000)
    leakage_scan = st.checkbox("Single-feature leakage scan", value=True)
    st.markdown("**Performance boosters** (all chosen on training data only)")
    tune = st.checkbox("Hyperparameter tuning", value=True, help="Randomised search over a fixed range per model.")
    n_iter = st.slider("Settings tried per model", 5, 50, 15, disabled=not tune, help="More = better scores, slower.")
    ensemble = st.checkbox("Ensemble of the 3 best models", value=True)
    imbalance_label = st.selectbox(
        "Class imbalance handling", ["Auto (CV chooses: none / class weights / SMOTE)", "SMOTE", "Class weights", "None"],
        help="Used for classification when the minority class is under 35% of rows. SMOTE runs inside training folds only.",
    )
    tune_threshold = st.checkbox("Tune decision threshold (binary classification)", value=True,
                                 help="Moves the 0.5 cut-off to maximise the primary metric; usually raises recall and F1.")

@st.cache_data(show_spinner=False)
def missing_overview(data: pd.DataFrame, target_col: str) -> pd.DataFrame:
    clean, _ = prepare_dataframe(data, target_col)  # blanks like " " or "?" count as missing
    rows = [{"column": c, "missing %": round(100 * clean[c].isna().mean(), 1),
             "numeric": pd.api.types.is_numeric_dtype(clean[c])}
            for c in clean.columns if c != target_col and clean[c].isna().any()]
    return pd.DataFrame(rows, columns=["column", "missing %", "numeric"])


gaps = missing_overview(df, target)
with st.sidebar.expander(f"Missing values ({len(gaps)} column{'s' if len(gaps) != 1 else ''} with gaps)"):
    num_label = {m: ("Auto (per column)" if m == "auto" else METHOD_LABELS[m]) for m in NUMERIC_METHODS}
    cat_label = {m: ("Auto (per column)" if m == "auto" else METHOD_LABELS[m]) for m in CATEGORICAL_METHODS}
    imputation = st.selectbox("Numeric columns", NUMERIC_METHODS, format_func=num_label.get,
                              help="Auto: mean/median for few gaps, MICE / model-based / KNN when other columns "
                                   "can predict the gaps, median + 'was missing' flag when gaps are heavy.")
    cat_imputation = st.selectbox("Categorical columns", CATEGORICAL_METHODS, format_func=cat_label.get,
                                  help="Auto: mode for < 5% gaps, otherwise a separate 'Missing' category.")
    imputation_overrides = {}
    if len(gaps):
        st.caption("Per-column method (overrides the settings above):")
        editor = gaps.assign(method="auto")
        edited = st.data_editor(
            editor, hide_index=True, width="stretch", disabled=["column", "missing %", "numeric"],
            column_config={"method": st.column_config.SelectboxColumn(
                "method", options=sorted(set(NUMERIC_METHODS + CATEGORICAL_METHODS)), required=True)},
            key=f"impute_editor_{dataset_name}_{target}",
        )
        imputation_overrides = {r["column"]: r["method"] for r in edited.to_dict("records") if r["method"] != "auto"}
    else:
        st.caption("No missing values in this dataset.")

run = st.sidebar.button("▶ Run AutoResearch", type="primary", width="stretch")

# ------------------------------------------------------------------ run
if run:
    cfg = ExperimentConfig(
        target=target, dataset_name=dataset_name, task=task, random_seed=int(seed), test_size=float(test_size),
        cv_folds=int(cv_folds), n_repeats=int(n_repeats), max_rows=int(max_rows) or None, models=models or None,
        drop_columns=drop, primary_metric=None if metric == "auto" else metric, leakage_scan=leakage_scan,
        tune=tune, n_iter=int(n_iter), ensemble=ensemble, tune_threshold=tune_threshold,
        imbalance={"SMOTE": "smote", "Class weights": "class_weight", "None": "none"}.get(imbalance_label, "auto"),
        categorical_columns=force_cat, numeric_columns=force_num,
        imputation=imputation, cat_imputation=cat_imputation, imputation_overrides=imputation_overrides,
    )
    bar = st.progress(0.0, text="Starting…")
    try:
        outcome = AutoResearchAgent(cfg, progress=lambda m, f: bar.progress(min(f, 1.0), text=m)).run(df)
    except Exception as exc:  # show the error in the UI rather than a stack trace
        bar.empty()
        st.error(f"The run failed: {exc}")
        st.stop()
    bar.empty()
    st.session_state["outcome"] = outcome.to_dict()

o = st.session_state.get("outcome")
st.title(f"AutoResearch AI · {dataset_name}")
if o is None or o["config"]["dataset_name"] != dataset_name:
    st.info("Choose settings in the sidebar and press **Run AutoResearch**.")
    st.subheader("Data preview")
    st.dataframe(df.head(50), width="stretch")
    st.stop()

# ------------------------------------------------------------------ results
primary = o["primary_metric"]
best = next(r for r in o["results"] if r["name"] == o["best_model"])
counts = {s: sum(c["status"] == s for c in o["checks"]) for s in ("pass", "warn", "fail")}

c1, c2, c3, c4 = st.columns(4)
c1.metric("Task", o["task"]["task"].title())
c2.metric("Best model", o["best_model"])
c3.metric(f"Test {primary}", f"{best['test_metrics'].get(primary, float('nan')):.4f}")
c4.metric("Checks", f"{counts['pass']} ✅  {counts['warn']} ⚠️  {counts['fail']} ❌")
st.markdown(o["summary"])

tabs = st.tabs(["Dataset", "Preprocessing", "Results", "Reliability", "Agent trace", "Report"])

with tabs[0]:
    p = o["profile"]
    a, b, c, d = st.columns(4)
    a.metric("Rows", f"{p['n_rows']:,}")
    b.metric("Columns", p["n_columns"])
    c.metric("Missing cells", f"{p['missing_pct']}%")
    d.metric("Duplicate rows", p["duplicate_rows"])
    st.markdown(f"**Detected task:** {o['task']['task']} ({o['task']['confidence']}). {o['task']['reason']}")
    if p.get("conversions"):
        st.markdown("**Type repairs made automatically**")
        for c in p["conversions"]:
            st.markdown(f"- `{c['column']}`: {c['change']}")
    st.caption("“Used as” is how each column is modelled; “Why” explains the decision. Override in Experiment settings.")
    cols_df = pd.DataFrame(p["columns"]).rename(columns={"kind": "used as", "reason": "why"})
    st.dataframe(cols_df[["column", "dtype", "used as", "why", "missing", "missing_pct", "n_unique", "example"]],
                 width="stretch", hide_index=True)
    st.subheader("Target distribution")
    st.bar_chart(df[o["config"]["target"]].value_counts().sort_index())

with tabs[1]:
    for step in o["preprocessing_steps"]:
        st.markdown(f"- {step}")
    imp = pd.DataFrame(o.get("imputation", []))
    st.subheader("Missing values")
    if len(imp) and (imp["missing_pct"] > 0).any():
        st.caption("Decided on the training data only. A 'was missing' flag is an extra 0/1 feature telling the "
                   "model the value was originally blank.")
        st.dataframe(imp[imp["missing_pct"] > 0].rename(columns={"missing_pct": "missing % (train)",
                                                                 "missing_flag": "'was missing' flag"}),
                     width="stretch", hide_index=True)
    else:
        st.caption("No missing values in the training data.")
    fp = o["feature_plan"]
    a, b = st.columns(2)
    a.markdown("**Numeric features**\n\n" + (", ".join(f"`{c}`" for c in fp["numeric"]) or "none"))
    b.markdown("**Categorical features**\n\n" + (", ".join(f"`{c}`" for c in fp["categorical"]) or "none"))

with tabs[2]:
    st.markdown(f"Primary metric: **{primary}** ({'higher' if HIGHER_IS_BETTER[primary] else 'lower'} is better). {o['primary_metric_reason']}")
    rows = []
    for r in o["results"]:
        row = {"Model": r["name"], f"CV {primary}": r["cv_mean"], "CV sd": r["cv_std"],
               f"Repeat {primary}": r["repeat_mean"], "Repeat sd": r["repeat_std"], "Fit (s)": r["fit_seconds"],
               "How configured": r.get("notes", "")}
        row.update({f"Test {k}": v for k, v in r["test_metrics"].items()})
        rows.append(row)
    table = pd.DataFrame(rows)
    st.dataframe(table.style.format(precision=4), width="stretch", hide_index=True)

    chart_df = pd.DataFrame([
        {"Model": r["name"], "mean": r["cv_mean"], "low": r["cv_mean"] - r["cv_std"], "high": r["cv_mean"] + r["cv_std"]}
        for r in o["results"]
    ])
    base = alt.Chart(chart_df).encode(y=alt.Y("Model:N", sort=None, title=None))
    st.altair_chart(
        base.mark_bar().encode(x=alt.X("mean:Q", title=f"CV {primary} (mean ± sd)"))
        + base.mark_rule(color="black").encode(x="low:Q", x2="high:Q"),
        width="stretch",
    )

    preds = o["predictions"]
    if o["task"]["task"] == "classification":
        labels = o["class_labels"]
        cm = pd.crosstab(
            pd.Series([labels[i] for i in preds["y_true"]], name="Actual"),
            pd.Series([labels[i] for i in preds["y_pred"]], name="Predicted"),
        )
        st.subheader(f"Confusion matrix · {o['best_model']}")
        st.dataframe(cm, width="stretch")
    else:
        st.subheader(f"Predicted vs actual · {o['best_model']}")
        pv = pd.DataFrame({"actual": preds["y_true"], "predicted": preds["y_pred"]})
        st.altair_chart(
            alt.Chart(pv).mark_circle(opacity=0.35).encode(x="actual:Q", y="predicted:Q"),
            width="stretch",
        )
    if o["feature_importance"]:
        st.subheader(f"Top features · {o['best_model']}")
        fi = pd.DataFrame(o["feature_importance"])
        st.altair_chart(
            alt.Chart(fi).mark_bar().encode(x="importance:Q", y=alt.Y("feature:N", sort="-x", title=None)),
            width="stretch",
        )

with tabs[3]:
    checks = pd.DataFrame(o["checks"])
    checks["status"] = checks["status"].map(STATUS_BADGE)
    st.dataframe(checks[["status", "name", "category", "message"]], width="stretch", hide_index=True)
    if o["leakage_scores"]:
        st.subheader("Single-feature predictive power (leakage scan)")
        st.caption("Each bar is a small model trained on one column alone. A column near 1.0 is likely leaking the target.")
        ls = pd.DataFrame(o["leakage_scores"])
        st.altair_chart(
            alt.Chart(ls).mark_bar().encode(x=alt.X("score:Q", title=ls["metric"].iloc[0]), y=alt.Y("feature:N", sort="-x", title=None)),
            width="stretch",
        )

with tabs[4]:
    st.dataframe(pd.DataFrame(o["trace"]), width="stretch", hide_index=True)
    st.caption(f"Run folder: `{o['run_dir']}`")

with tabs[5]:
    st.download_button("Download report (Markdown)", o["report_markdown"], file_name=f"{o['run_id']}_report.md")
    st.markdown(o["report_markdown"])
