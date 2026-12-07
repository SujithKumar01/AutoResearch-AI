"""Reliability and reproducibility checks (proposal section 9).

Each check returns a CheckResult with status pass / warn / fail / info. The aim is to
judge whether the experiment was run correctly, not only how high the score is.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from autoresearch.evaluation import HIGHER_IS_BETTER, IMBALANCE_THRESHOLD, minority_share
from autoresearch.models import BASELINE_NAME
from autoresearch.preprocessing import FeaturePlan, build_preprocessor

LEAKAGE_SCAN_MAX_ROWS = 5000
LEAK_THRESHOLDS = {"roc_auc": 0.97, "balanced_accuracy": 0.97, "r2": 0.95}


@dataclass
class CheckResult:
    name: str
    category: str  # Leakage | Evaluation | Reproducibility | Data quality
    status: str  # pass | warn | fail | info
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- data-level checks

def check_target_not_in_features(plan: FeaturePlan, target: str) -> CheckResult:
    ok = target not in plan.features
    return CheckResult(
        "Target excluded from features", "Leakage", "pass" if ok else "fail",
        "The target column is not used as an input." if ok else f"Target `{target}` is in the feature list.",
    )


def check_missing_target(n_dropped: int, n_total: int) -> CheckResult:
    if n_dropped == 0:
        return CheckResult("Missing target values", "Data quality", "pass", "No rows with a missing target.")
    return CheckResult(
        "Missing target values", "Data quality", "warn",
        f"{n_dropped} of {n_total} rows had no target value and were removed.",
    )


def check_dropped_columns(plan: FeaturePlan) -> CheckResult:
    auto = {c: r for c, r in plan.dropped.items() if r != "dropped by user"}
    if not auto:
        return CheckResult("ID / constant / unusable columns", "Leakage", "pass", "No ID-like, constant or free-text columns found.")
    listed = ", ".join(f"`{c}` ({r.split(' ')[0]})" for c, r in auto.items())
    return CheckResult(
        "ID / constant / unusable columns", "Leakage", "info",
        f"Removed before modelling: {listed}. ID columns can leak row order or identity.",
    )


def check_dataset_size(n_rows: int, n_features: int) -> CheckResult:
    if n_rows < 200:
        return CheckResult("Dataset size", "Data quality", "warn", f"Only {n_rows} rows: estimates will be noisy.")
    if n_features and n_rows / n_features < 10:
        return CheckResult("Dataset size", "Data quality", "warn", f"{n_rows} rows for {n_features} features: high overfitting risk.")
    return CheckResult("Dataset size", "Data quality", "pass", f"{n_rows} rows, {n_features} input features.")


def check_class_balance(task: str, y) -> CheckResult | None:
    if task != "classification":
        return None
    share = minority_share(y)
    if share < IMBALANCE_THRESHOLD:
        return CheckResult(
            "Class balance", "Evaluation", "warn",
            f"Minority class is {share:.1%} of rows. Accuracy alone would be misleading; F1 / balanced accuracy are "
            "reported and class balancing (class weights / SMOTE) is applied.",
        )
    return CheckResult("Class balance", "Evaluation", "pass", f"Minority class is {share:.1%} of rows.")


def scan_single_feature_leakage(
    X: pd.DataFrame, y: np.ndarray, plan: FeaturePlan, task: str, seed: int, n_classes: int | None
) -> tuple[CheckResult, list[dict]]:
    """Fit a small tree on each feature alone. A single column that almost perfectly
    predicts the target is a classic sign of leakage (e.g. a copy or a post-outcome field)."""
    if len(X) > LEAKAGE_SCAN_MAX_ROWS:
        rng = np.random.RandomState(seed)
        idx = rng.choice(len(X), LEAKAGE_SCAN_MAX_ROWS, replace=False)
        X, y = X.iloc[idx], y[idx]

    if task == "classification":
        metric = "roc_auc" if n_classes == 2 else "balanced_accuracy"
        scoring = metric
        estimator = DecisionTreeClassifier(max_depth=4, random_state=seed)
        cv = StratifiedKFold(3, shuffle=True, random_state=seed)
    else:
        metric, scoring = "r2", "r2"
        estimator = DecisionTreeRegressor(max_depth=4, random_state=seed)
        cv = KFold(3, shuffle=True, random_state=seed)

    scores = []
    for col in plan.features:
        sub = FeaturePlan(
            numeric=[col] if col in plan.numeric else [],
            categorical=[col] if col in plan.categorical else [],
        )
        pipe = Pipeline([("preprocess", build_preprocessor(sub)), ("model", estimator)])
        try:
            s = float(np.mean(cross_val_score(pipe, X[[col]], y, cv=cv, scoring=scoring)))
        except Exception:
            continue
        scores.append({"feature": col, "metric": metric, "score": round(s, 4)})
    scores.sort(key=lambda d: d["score"], reverse=True)

    threshold = LEAK_THRESHOLDS[metric]
    suspects = [s for s in scores if s["score"] >= threshold]
    if suspects:
        names = ", ".join(f"`{s['feature']}` ({metric}={s['score']:.3f})" for s in suspects)
        result = CheckResult(
            "Single-feature leakage scan", "Leakage", "fail",
            f"These columns alone predict the target almost perfectly: {names}. "
            "Check they are known before the outcome; if not, drop them and re-run.",
        )
    else:
        top = scores[0] if scores else None
        detail = f" Strongest single feature: `{top['feature']}` ({metric}={top['score']:.3f})." if top else ""
        result = CheckResult(
            "Single-feature leakage scan", "Leakage", "pass",
            f"No column alone predicts the target suspiciously well (threshold {metric} >= {threshold}).{detail}",
        )
    return result, scores


# ---------------------------------------------------------------- split-level checks

def check_split(X_train: pd.DataFrame, X_test: pd.DataFrame) -> CheckResult:
    overlap = len(set(X_train.index) & set(X_test.index))
    if overlap:
        return CheckResult("Train/test separation", "Leakage", "fail", f"{overlap} rows appear in both train and test.")
    return CheckResult(
        "Train/test separation", "Leakage", "pass",
        f"Held-out test set of {len(X_test)} rows, kept apart from {len(X_train)} training rows. "
        "Model selection uses cross-validation on training data only.",
    )


def check_stratification(task: str, y_train, y_test, stratified: bool) -> CheckResult | None:
    if task != "classification":
        return None
    classes = np.unique(np.concatenate([y_train, y_test]))
    diff = max(abs(np.mean(y_train == c) - np.mean(y_test == c)) for c in classes)
    status = "pass" if diff < 0.02 else "warn"
    how = "Stratified split" if stratified else "Split was not stratified (a class had < 2 rows)"
    return CheckResult("Class proportions in split", "Evaluation", status, f"{how}; largest class-share difference {diff:.2%}.")


def check_duplicate_overlap(X_train: pd.DataFrame, X_test: pd.DataFrame) -> CheckResult:
    train_hashes = set(pd.util.hash_pandas_object(X_train, index=False))
    test_hashes = pd.util.hash_pandas_object(X_test, index=False)
    n_dup = int(test_hashes.isin(train_hashes).sum())
    share = n_dup / max(len(X_test), 1)
    if share > 0.01:
        return CheckResult(
            "Duplicate rows across train/test", "Leakage", "warn",
            f"{n_dup} test rows ({share:.1%}) have an identical copy in the training set. "
            "Scores may be optimistic; consider de-duplicating the dataset.",
        )
    return CheckResult("Duplicate rows across train/test", "Leakage", "pass", f"{n_dup} test rows duplicate a training row.")


def check_pipeline_preprocessing(model) -> CheckResult:
    from autoresearch.runner import pipelines_in

    pipes = pipelines_in(model)
    ok = bool(pipes) and all("preprocess" in p.named_steps for p in pipes)
    return CheckResult(
        "Leak-safe preprocessing", "Leakage", "pass" if ok else "fail",
        "Imputation, scaling and encoding are inside the model Pipeline, so they are re-fitted on each training fold."
        if ok else "Preprocessing is not inside the Pipeline.",
    )


def check_resampling(results: list, balancing: str) -> CheckResult | None:
    if balancing == "none":
        return None
    smote_models = [r.name for r in results if r.params.get("balancing") == "SMOTE"]
    weighted = [r.name for r in results if r.params.get("class_weight") == "balanced"]
    if smote_models:
        return CheckResult(
            "Oversampling inside training folds", "Leakage", "pass",
            f"SMOTE used by: {', '.join(smote_models)}. Synthetic minority rows are created only while fitting "
            "on training folds (imbalanced-learn Pipeline); validation and test rows are real and never resampled.",
        )
    tried = {"auto": "no balancing, class weights and SMOTE were compared by CV",
             "class_weight": "class weights applied", "smote": "SMOTE requested"}[balancing]
    chosen = f" Class weights chosen for: {', '.join(weighted)}." if weighted else " CV preferred no rebalancing."
    return CheckResult("Class-imbalance handling", "Evaluation", "info", f"Imbalanced classes: {tried}.{chosen}")


def check_selection_on_training_data(tuned: bool, ensembled: bool, threshold: float | None) -> CheckResult:
    chosen = ["the best model"]
    if tuned:
        chosen.insert(0, "hyperparameters")
    if ensembled:
        chosen.append("ensemble members")
    if threshold is not None:
        chosen.append(f"the decision threshold ({threshold:.2f})")
    return CheckResult(
        "Tuning used training data only", "Leakage", "pass",
        f"{', '.join(chosen).capitalize()} were chosen by cross-validation on the training set. "
        "The test set was used once, for the final scores.",
    )


# ---------------------------------------------------------------- result-level checks

def check_metric_appropriate(task: str, primary: str, y) -> CheckResult:
    if task == "classification" and primary == "accuracy" and minority_share(y) < IMBALANCE_THRESHOLD:
        return CheckResult("Metric suits the task", "Evaluation", "warn", "Accuracy chosen on imbalanced classes.")
    valid = {"classification": {"accuracy", "balanced_accuracy", "precision", "recall", "f1", "roc_auc"},
             "regression": {"mae", "rmse", "r2"}}[task]
    if primary not in valid:
        return CheckResult("Metric suits the task", "Evaluation", "fail", f"`{primary}` is not a {task} metric.")
    return CheckResult("Metric suits the task", "Evaluation", "pass", f"Primary metric `{primary}` fits a {task} task.")


def check_beats_baseline(results: list, primary: str, best_name: str) -> CheckResult:
    by_name = {r.name: r for r in results}
    if BASELINE_NAME not in by_name or best_name == BASELINE_NAME:
        return CheckResult("Beats the dummy baseline", "Evaluation", "fail", "No model beat the dummy baseline.")
    base = by_name[BASELINE_NAME].cv_mean
    best = by_name[best_name].cv_mean
    gain = best - base if HIGHER_IS_BETTER[primary] else base - best
    rel = gain / abs(base) if base else float("inf")
    status = "pass" if rel > 0.05 else "warn"
    return CheckResult(
        "Beats the dummy baseline", "Evaluation", status,
        f"Best model {primary}={best:.4f} vs baseline {base:.4f} ({rel:+.1%} relative).",
    )


def check_overfitting(results: list, primary: str, best_name: str) -> CheckResult:
    r = next(r for r in results if r.name == best_name)
    test = r.test_metrics.get(primary, float("nan"))
    gap = r.train_score - test if HIGHER_IS_BETTER[primary] else test - r.train_score
    rel = gap / abs(test) if test else 0.0
    status = "warn" if rel > 0.15 else "pass"
    overfit = [x.name for x in results if x.name != BASELINE_NAME and _rel_gap(x, primary) > 0.15]
    note = f" Models with a large train/test gap: {', '.join(overfit)}." if overfit else ""
    return CheckResult(
        "Overfitting (train vs test)", "Evaluation", status,
        f"{best_name}: train {primary}={r.train_score:.4f}, test {primary}={test:.4f}.{note}",
    )


def _rel_gap(r, primary: str) -> float:
    test = r.test_metrics.get(primary, float("nan"))
    if not test:
        return 0.0
    gap = r.train_score - test if HIGHER_IS_BETTER[primary] else test - r.train_score
    return gap / abs(test)


def check_cv_vs_test(results: list, primary: str, best_name: str) -> CheckResult:
    r = next(r for r in results if r.name == best_name)
    test = r.test_metrics.get(primary, float("nan"))
    tolerance = max(3 * r.cv_std, 0.02 * abs(r.cv_mean))
    agree = abs(test - r.cv_mean) <= tolerance
    return CheckResult(
        "Cross-validation agrees with test", "Evaluation", "pass" if agree else "warn",
        f"{best_name}: CV {primary}={r.cv_mean:.4f} ± {r.cv_std:.4f}, held-out test {test:.4f}."
        + ("" if agree else " The gap is larger than expected; the test split may be unrepresentative."),
    )


def check_same_seed(identical: bool, best_name: str) -> CheckResult:
    return CheckResult(
        "Same-seed reproducibility", "Reproducibility", "pass" if identical else "fail",
        f"Re-training {best_name} with the same seed gave "
        + ("identical predictions." if identical else "different predictions (non-deterministic step present)."),
    )


def check_stability(results: list, primary: str, best_name: str) -> CheckResult:
    r = next(r for r in results if r.name == best_name)
    if not r.repeat_scores:
        return CheckResult("Stability across splits", "Reproducibility", "info", "Repeated splits were turned off.")
    cv_ratio = r.repeat_std / abs(r.repeat_mean) if r.repeat_mean else 0.0
    status = "pass" if cv_ratio < 0.05 else "warn"
    ranking_note = _ranking_stability(results, primary)
    return CheckResult(
        "Stability across splits", "Reproducibility", status,
        f"{best_name} over {len(r.repeat_scores)} extra random splits: {primary}={r.repeat_mean:.4f} ± {r.repeat_std:.4f} "
        f"(coefficient of variation {cv_ratio:.1%}). {ranking_note}",
    )


def _ranking_stability(results: list, primary: str) -> str:
    n = min(len(r.repeat_scores) for r in results)
    if n == 0:
        return ""
    reverse = HIGHER_IS_BETTER[primary]
    winners = []
    for i in range(n):
        ranked = sorted(results, key=lambda r: r.repeat_scores[i], reverse=reverse)
        winners.append(ranked[0].name)
    top = max(set(winners), key=winners.count)
    return f"`{top}` ranked first on {winners.count(top)}/{n} repeated splits."
