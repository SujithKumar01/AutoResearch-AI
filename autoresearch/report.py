"""Structured experiment report (Markdown)."""

from __future__ import annotations

from autoresearch.evaluation import HIGHER_IS_BETTER

STATUS_ICON = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "info": "INFO"}


def _fmt(v) -> str:
    return f"{v:.4f}" if isinstance(v, float) else str(v)


def build_report(o: dict) -> str:
    """o is ExperimentOutcome.to_dict()."""
    cfg, prof, task = o["config"], o["profile"], o["task"]
    primary = o["primary_metric"]
    direction = "higher is better" if HIGHER_IS_BETTER[primary] else "lower is better"
    lines = [
        f"# AutoResearch AI experiment report: {cfg['dataset_name']}",
        "",
        f"- **Run ID:** `{o['run_id']}`",
        f"- **Created:** {o['created_at']}",
        f"- **Dataset fingerprint (SHA-256):** `{o['dataset_fingerprint'][:16]}…`",
        f"- **Target:** `{cfg['target']}`",
        f"- **Task:** {task['task']} (confidence: {task['confidence']}). {task['reason']}",
        f"- **Primary metric:** `{primary}` ({direction}). {o['primary_metric_reason']}",
        f"- **Best model:** **{o['best_model']}**",
        "",
        "## 1. Summary",
        "",
        o["summary"],
        "",
        "## 2. Dataset",
        "",
        f"{prof['n_rows']} rows × {prof['n_columns']} columns; {prof['missing_cells']} missing cells "
        f"({prof['missing_pct']}%); {prof['duplicate_rows']} duplicate rows.",
    ]
    if o.get("rows_used") and o["rows_used"] < prof["n_rows"]:
        lines.append(f"\nA seeded sample of {o['rows_used']} rows was used (max_rows={cfg['max_rows']}).")
    if prof.get("conversions"):
        lines += ["", "**Type repairs:**", ""]
        lines += [f"- `{c['column']}`: {c['change']}" for c in prof["conversions"]]
    lines += ["", "| Column | Type | Used as | Why | Missing % | Unique |", "|---|---|---|---|---|---|"]
    for c in prof["columns"]:
        lines.append(f"| {c['column']} | {c['dtype']} | {c['kind']} | {c.get('reason', '')} | {c['missing_pct']} | {c['n_unique']} |")

    lines += ["", "## 3. Preprocessing", ""]
    lines += [f"- {s}" for s in o["preprocessing_steps"]]
    gaps = [r for r in o.get("imputation", []) if r["missing_pct"] > 0]
    if gaps:
        lines += ["", "### Missing values", "", "| Column | Type | Missing % (train) | Method | Why | 'Was missing' flag |",
                  "|---|---|---|---|---|---|"]
        for r in gaps:
            lines.append(f"| {r['column']} | {r['type']} | {r['missing_pct']} | {r['method']} | {r['reason']} | "
                         f"{'yes' if r['missing_flag'] else 'no'} |")
    elif o.get("imputation") is not None:
        lines += ["", "No missing values in the training data; imputers are kept only as a safety net."]

    lines += [
        "", "## 4. Experimental setup", "",
        f"- Train/test split: {int((1 - cfg['test_size']) * 100)}/{int(cfg['test_size'] * 100)}"
        f"{' (stratified)' if o.get('stratified') else ''}, seed {cfg['random_seed']}.",
        f"- Model selection: {cfg['cv_folds']}-fold cross-validation on the training set only.",
        f"- Stability: {cfg['n_repeats']} extra train/test splits with different seeds.",
        f"- Models: {', '.join(r['name'] for r in o['results'])}.",
        "- Hyperparameter tuning: "
        + (f"randomised search, {cfg.get("n_iter", 0)} settings per model, 3-fold CV on (up to 10,000 rows of) the training set."
           if cfg.get("tune") else "off (default settings)."),
        f"- Ensemble of the 3 best models: {'on' if cfg.get('ensemble') else 'off'}.",
        f"- Decision-threshold tuning (binary classification): {'on' if cfg.get('tune_threshold') else 'off'}.",
        f"- Missing values: numeric `{cfg.get('imputation', 'auto')}`, categorical `{cfg.get('cat_imputation', 'auto')}`"
        + (f", per-column overrides {cfg['imputation_overrides']}" if cfg.get("imputation_overrides") else "") + ".",
        f"- Class-imbalance handling: {cfg.get('imbalance', 'none')} "
        "(auto = CV compares no balancing, class weights and SMOTE per model; used only when the minority class < 35%).",
        "",
        "## 5. Results",
        "",
    ]
    metric_names = list(o["results"][0]["test_metrics"].keys())
    header = ["Model", f"CV {primary} (mean ± sd)", f"Repeats {primary} (mean ± sd)"] + [f"Test {m}" for m in metric_names]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for r in o["results"]:
        name = f"**{r['name']}**" if r["name"] == o["best_model"] else r["name"]
        row = [name, f"{r['cv_mean']:.4f} ± {r['cv_std']:.4f}", f"{r['repeat_mean']:.4f} ± {r['repeat_std']:.4f}"]
        row += [_fmt(r["test_metrics"].get(m, "")) for m in metric_names]
        lines.append("| " + " | ".join(row) + " |")

    lines += ["", "### Model settings", "", "| Model | How it was configured | Chosen settings |", "|---|---|---|"]
    for r in o["results"]:
        chosen = ", ".join(f"{k}={v}" for k, v in r.get("params", {}).items()) if r.get("notes", "").startswith(("tuned", "averages", "predicts")) else "defaults"
        lines.append(f"| {r['name']} | {r.get('notes', '')} | {chosen} |")

    if o.get("feature_importance"):
        lines += ["", f"### Top features ({o['best_model']})", "", "| Feature | Importance |", "|---|---|"]
        for f in o["feature_importance"][:10]:
            lines.append(f"| {f['feature']} | {f['importance']:.4f} |")

    lines += ["", "## 6. Reliability and reproducibility checks", "", "| Status | Check | Category | Detail |", "|---|---|---|---|"]
    for c in o["checks"]:
        lines.append(f"| {STATUS_ICON[c['status']]} | {c['name']} | {c['category']} | {c['message']} |")

    lines += ["", "## 7. Agent trace", "", "| Stage | Status | Seconds | Notes |", "|---|---|---|---|"]
    for s in o["trace"]:
        lines.append(f"| {s['stage']} | {s['status']} | {s['seconds']:.2f} | {s['notes']} |")

    env = o["environment"]
    pkgs = ", ".join(f"{k} {v}" for k, v in env["packages"].items())
    lines += [
        "", "## 8. Reproducibility record", "",
        f"- Python {env['python']} on {env['platform']}",
        f"- Packages: {pkgs}",
        f"- Full configuration: `experiments/{o['run_id']}/config.json`",
        "- Re-run: `python scripts/run_experiment.py --config experiments/" + o["run_id"] + "/config.json --data <same file>`",
        "",
        "## 9. Limitations",
        "",
        "- Only a fixed candidate model set with default hyperparameters is explored; the selected model is not "
        "guaranteed to be the globally best model.",
        "- The leakage scan detects statistical leakage (a column that alone predicts the target). It cannot know "
        "whether a column is only available after the outcome; that needs domain knowledge.",
        "",
    ]
    return "\n".join(lines)
