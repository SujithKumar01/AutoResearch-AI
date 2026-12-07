"""Experiment runner: split, tune, cross-validate, ensemble, tune threshold, test, repeat.

Everything that chooses something (hyperparameters, which models go in the ensemble, the
decision threshold, the best model) uses the training set only, through cross-validation.
The held-out test set is used once, at the end, to report the final scores.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd
from joblib import Memory, Parallel, delayed
from sklearn.base import clone
from sklearn.ensemble import VotingClassifier, VotingRegressor
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from sklearn.model_selection import (
    FixedThresholdClassifier,
    KFold,
    RandomizedSearchCV,
    StratifiedKFold,
    cross_val_predict,
    cross_validate,
    train_test_split,
)
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, RandomForestClassifier, RandomForestRegressor
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline as ImbPipeline
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

from autoresearch.evaluation import HIGHER_IS_BETTER, better, compute_metrics, scorer_sign, sklearn_scorer
from autoresearch.models import BASELINE_NAME, ENSEMBLE_NAME, get_models, search_space
from autoresearch.preprocessing import FeaturePlan, build_preprocessor

TUNE_MAX_ROWS = 10_000  # the search runs on a sample this size; final scores use all training rows
THRESHOLD_METRICS = {"f1": f1_score, "accuracy": accuracy_score, "balanced_accuracy": balanced_accuracy_score}


@dataclass
class ModelResult:
    name: str
    cv_scores: list[float]
    cv_mean: float
    cv_std: float
    train_score: float
    test_metrics: dict
    repeat_scores: list[float]
    fit_seconds: float
    params: dict = field(default_factory=dict)
    notes: str = ""

    @property
    def repeat_mean(self) -> float:
        return float(np.mean(self.repeat_scores)) if self.repeat_scores else float("nan")

    @property
    def repeat_std(self) -> float:
        return float(np.std(self.repeat_scores)) if self.repeat_scores else float("nan")

    def to_dict(self) -> dict:
        return {
            "name": self.name, "cv_scores": self.cv_scores, "cv_mean": self.cv_mean, "cv_std": self.cv_std,
            "train_score": self.train_score, "test_metrics": self.test_metrics,
            "repeat_scores": self.repeat_scores, "repeat_mean": self.repeat_mean, "repeat_std": self.repeat_std,
            "fit_seconds": self.fit_seconds, "params": self.params, "notes": self.notes,
        }


@dataclass
class RunOutput:
    results: list[ModelResult]
    best_model: str
    best_pipeline: object
    X_train: pd.DataFrame
    X_test: pd.DataFrame
    y_train: np.ndarray
    y_test: np.ndarray
    best_test_pred: np.ndarray
    same_seed_identical: bool
    stratified: bool
    threshold: float | None = None
    balancing: str = "none"


_MEMORY: Memory | None = None  # caches fitted preprocessing (imputation can be slow) during a run


def make_pipeline(plan: FeaturePlan, model, sampler=None) -> Pipeline:
    """Preprocessing + model. With a sampler (SMOTE), an imbalanced-learn Pipeline is used:
    it resamples only while fitting, so validation and test rows are never oversampled."""
    if sampler is None:
        return Pipeline([("preprocess", build_preprocessor(plan)), ("model", clone(model))], memory=_MEMORY)
    sampler = sampler if isinstance(sampler, str) else clone(sampler)
    return ImbPipeline([("preprocess", build_preprocessor(plan)), ("sampler", sampler), ("model", clone(model))],
                       memory=_MEMORY)


def make_smote(y_train, seed: int) -> SMOTE | None:
    """SMOTE with k_neighbors small enough for the rarest class in a CV training fold."""
    min_count = int(np.unique(y_train, return_counts=True)[1].min())
    k = min(5, int(min_count * 0.5) - 1)
    return SMOTE(k_neighbors=k, random_state=seed) if k >= 1 else None


def split(X, y, task: str, test_size: float, seed: int):
    stratify = None
    if task == "classification" and np.unique(y, return_counts=True)[1].min() >= 2:
        stratify = y
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=test_size, random_state=seed, stratify=stratify)
    return X_tr, X_te, y_tr, y_te, stratify is not None


def _evaluate(est, task: str, X, y, n_classes):
    pred = est.predict(X)
    proba = est.predict_proba(X) if task == "classification" and hasattr(est, "predict_proba") else None
    return pred, compute_metrics(task, y, pred, proba, n_classes)


def _set_params_ending(est, suffix: str, value):
    keys = [k for k in est.get_params(deep=True) if k == suffix or k.endswith(f"__{suffix}")]
    if keys:
        est.set_params(**{k: value for k in keys})
    return est


def _set_seed(est, seed: int):
    return _set_params_ending(est, "random_state", seed)


FORESTS = (RandomForestClassifier, RandomForestRegressor, ExtraTreesClassifier, ExtraTreesRegressor)


def _multithread_forests(est):
    """Single fits: let forests use all cores. Boosting libraries stay single-threaded
    (on small data their threading is much slower than one thread)."""
    params = est.get_params(deep=True)
    keys = [k for k in params if k.endswith("__n_jobs") and isinstance(params[k.removesuffix("__n_jobs")], FORESTS)]
    if keys:
        est.set_params(**{k: -1 for k in keys})
    return est


def _fit_and_score(est, X, y, task, test_size, seed, n_classes, primary):
    X_tr, X_te, y_tr, y_te, _ = split(X, y, task, test_size, seed)
    model = _set_seed(clone(est), seed).fit(X_tr, y_tr)
    _, metrics = _evaluate(model, task, X_te, y_te, n_classes)
    return float(metrics.get(primary, np.nan))


def _tuning_sample(X, y, task, seed):
    if len(X) <= TUNE_MAX_ROWS:
        return X, y
    strat = y if task == "classification" else None
    X_s, _, y_s, _ = train_test_split(X, y, train_size=TUNE_MAX_ROWS, random_state=seed, stratify=strat)
    return X_s, y_s


def _fmt_param(v):
    if isinstance(v, (float, np.floating)):
        return float(f"{float(v):.4g}")
    return v if isinstance(v, (int, str, type(None))) else repr(v)


def _slug(name: str) -> str:
    return name.lower().replace(" ", "_").replace("(", "").replace(")", "")


def run_experiments(*args, **kwargs) -> "RunOutput":
    # Models run single-threaded; parallelism comes from running folds/splits side by side.
    global _MEMORY
    cache_dir = tempfile.mkdtemp(prefix="autoresearch-cache-")
    _MEMORY = Memory(cache_dir, verbose=0)
    try:
        with threadpool_limits(limits=1, user_api="openmp"):
            return _run_experiments(*args, **kwargs)
    finally:
        _MEMORY = None
        shutil.rmtree(cache_dir, ignore_errors=True)


def _run_experiments(
    X: pd.DataFrame,
    y: np.ndarray,
    task: str,
    plan: FeaturePlan,
    primary_metric: str,
    *,
    seed: int = 42,
    test_size: float = 0.2,
    cv_folds: int = 5,
    n_repeats: int = 3,
    model_names: list[str] | None = None,
    n_classes: int | None = None,
    tune: bool = True,
    n_iter: int = 15,
    ensemble: bool = True,
    tune_threshold: bool = True,
    imbalance: str = "none",
    progress: Callable[[str, float], None] | None = None,
) -> RunOutput:
    progress = progress or (lambda msg, frac: None)
    # While tuning, the search runs in parallel, so each model uses one thread.
    models = get_models(task, seed, model_names, n_jobs=1)
    X_tr, X_te, y_tr, y_te, stratified = split(X, y, task, test_size, seed)

    cv_cls = StratifiedKFold if stratified else KFold
    cv = cv_cls(n_splits=cv_folds, shuffle=True, random_state=seed)
    tune_cv = cv_cls(n_splits=min(3, cv_folds), shuffle=True, random_state=seed)
    scorer = sklearn_scorer(primary_metric, n_classes)
    sign = scorer_sign(primary_metric)

    results: list[ModelResult] = []
    estimators: dict[str, object] = {}  # unfitted, final configuration of each model
    fitted: dict[str, tuple[object, np.ndarray]] = {}

    def assess(name, est, params, notes="", cv_scores=None) -> ModelResult:
        if cv_scores is None:
            out = cross_validate(est, X_tr, y_tr, cv=cv, scoring=scorer, error_score="raise", n_jobs=-1)
            cv_scores = [float(sign * s) for s in out["test_score"]]
        start = time.perf_counter()
        model = _multithread_forests(clone(est)).fit(X_tr, y_tr)
        fit_seconds = time.perf_counter() - start
        test_pred, test_metrics = _evaluate(model, task, X_te, y_te, n_classes)
        _, train_metrics = _evaluate(model, task, X_tr, y_tr, n_classes)

        # Stability: re-split with new seeds, re-fit the same configuration, re-test.
        repeat_scores = Parallel(n_jobs=-1)(
            delayed(_fit_and_score)(est, X, y, task, test_size, seed + 1000 * (r + 1), n_classes, primary_metric)
            for r in range(n_repeats)
        )

        result = ModelResult(
            name=name, cv_scores=cv_scores, cv_mean=float(np.mean(cv_scores)), cv_std=float(np.std(cv_scores)),
            train_score=float(train_metrics.get(primary_metric, np.nan)), test_metrics=test_metrics,
            repeat_scores=repeat_scores, fit_seconds=round(fit_seconds, 3), params=params, notes=notes,
        )
        results.append(result)
        estimators[name] = est
        fitted[name] = (model, test_pred)
        return result

    # 1. Each candidate model, with a bounded hyperparameter search on the training set.
    n_steps = len(models) + 2
    # Class-imbalance handling (classification only).
    balancing = imbalance if task == "classification" else "none"
    smote = make_smote(y_tr, seed) if balancing in {"auto", "smote"} else None
    if smote is None and balancing == "smote":
        balancing = "class_weight"  # too few minority rows for SMOTE neighbours
    class_weights = {"auto": [None, "balanced"], "class_weight": ["balanced"]}.get(balancing, [None])

    for i, (name, model) in enumerate(models.items()):
        is_base = name == BASELINE_NAME
        sampler = None
        if not is_base and balancing == "smote":
            sampler = smote
        elif not is_base and balancing == "auto" and smote is not None:
            sampler = "passthrough" if tune else smote  # untuned: apply SMOTE directly
        pipe = make_pipeline(plan, model, sampler)
        if not is_base and not tune and balancing == "class_weight" and "class_weight" in model.get_params():
            pipe.set_params(model__class_weight="balanced")
        space = search_space(name, task, class_weights) if tune else {}
        if space and isinstance(sampler, str):
            space["sampler"] = ["passthrough", smote]  # let CV decide whether SMOTE helps
        params, notes = {}, "default settings"
        if sampler is smote and sampler is not None:
            params["balancing"] = "SMOTE"
        elif not is_base and not tune and balancing == "class_weight":
            params["balancing"] = "class weights"
        if space:
            progress(f"Tuning {name} ({n_iter} settings × {tune_cv.n_splits}-fold CV)", i / n_steps)
            search = RandomizedSearchCV(
                pipe, space, n_iter=n_iter, cv=tune_cv, scoring=scorer, random_state=seed,
                n_jobs=-1, refit=False, error_score=np.nan,
            )
            X_s, y_s = _tuning_sample(X_tr, y_tr, task, seed)
            search.fit(X_s, y_s)
            pipe = clone(pipe).set_params(**search.best_params_)
            for k, v in search.best_params_.items():
                if k == "sampler":
                    params["balancing"] = "none" if isinstance(v, str) else "SMOTE"
                else:
                    params[k.removeprefix("model__")] = _fmt_param(v)
            notes = f"tuned: best of {n_iter} settings"
        progress(f"Evaluating {name}", (i + 0.5) / n_steps)
        assess(name, pipe, params, notes)

    # 2. Ensemble: average the predictions of the three best models (by CV score).
    if ensemble:
        ranked = sorted((r for r in results if r.name != BASELINE_NAME),
                        key=lambda r: r.cv_mean, reverse=HIGHER_IS_BETTER[primary_metric])
        top = ranked[:3]
        if len(top) >= 2:
            progress(f"Building ensemble of {', '.join(r.name for r in top)}", len(models) / n_steps)
            members = [(_slug(r.name), clone(estimators[r.name])) for r in top]
            est = (VotingClassifier(members, voting="soft") if task == "classification" else VotingRegressor(members))
            assess(ENSEMBLE_NAME, est, {"members": ", ".join(r.name for r in top)},
                   notes="averages the predictions of the 3 best models")

    best = _pick_best(results, primary_metric)

    # 3. Decision threshold (binary classification): the default 0.5 cut-off is rarely best
    #    for imbalanced data. Pick it from out-of-fold training predictions.
    threshold, threshold_name = None, None
    if (
        tune_threshold and task == "classification" and n_classes == 2
        and primary_metric in THRESHOLD_METRICS and best.name != BASELINE_NAME
        and hasattr(fitted[best.name][0], "predict_proba")
    ):
        progress("Tuning the decision threshold", (len(models) + 1) / n_steps)
        base_est = estimators[best.name]
        oof = cross_val_predict(clone(base_est), X_tr, y_tr, cv=cv, method="predict_proba", n_jobs=-1)[:, 1]
        score_fn = THRESHOLD_METRICS[primary_metric]
        grid = np.round(np.arange(0.05, 0.951, 0.01), 2)
        scores = [score_fn(y_tr, (oof >= t).astype(int)) for t in grid]
        t = float(grid[int(np.argmax(scores))])
        if abs(t - 0.5) > 0.01:
            fold_scores = [float(score_fn(y_tr[va], (oof[va] >= t).astype(int))) for _, va in cv.split(X_tr, y_tr)]
            wrapped = FixedThresholdClassifier(clone(base_est), threshold=t, response_method="predict_proba")
            threshold_name = f"{best.name} + threshold {t:.2f}"
            assess(threshold_name, wrapped, {"threshold": t, "base model": best.name},
                   notes=f"predicts the positive class when probability ≥ {t:.2f} (default 0.50)",
                   cv_scores=fold_scores)
            threshold = t
            best = _pick_best(results, primary_metric)

    best_model, best_pred = fitted[best.name]

    # Reproducibility: same seed + same data must give the same predictions.
    progress("Checking same-seed reproducibility", 0.98)
    rerun = _multithread_forests(clone(estimators[best.name])).fit(X_tr, y_tr)
    # Tiny tolerance: multi-threaded float sums can differ in the last digit.
    same_seed_identical = bool(np.allclose(rerun.predict(X_te), best_pred, rtol=1e-9, atol=1e-12))

    progress("Experiments finished", 1.0)
    return RunOutput(
        results=results, best_model=best.name, best_pipeline=best_model,
        X_train=X_tr, X_test=X_te, y_train=y_tr, y_test=y_te, best_test_pred=best_pred,
        same_seed_identical=same_seed_identical, stratified=stratified,
        threshold=threshold if best.name == threshold_name else None,
        balancing=balancing,
    )


def _pick_best(results: list[ModelResult], primary: str) -> ModelResult:
    """Best by cross-validation score (never by test score)."""
    best = results[0]
    for r in results[1:]:
        if better(primary, r.cv_mean, best.cv_mean):
            best = r
    return best


def pipelines_in(est) -> list[Pipeline]:
    """All Pipelines inside a fitted estimator (plain, threshold-wrapped or ensemble)."""
    if isinstance(est, Pipeline):
        return [est]
    if hasattr(est, "estimator_"):
        return pipelines_in(est.estimator_)
    if hasattr(est, "estimators_"):
        return [p for e in est.estimators_ for p in pipelines_in(e)]
    return []


def feature_importance(est, top_n: int = 15) -> list[dict]:
    """Importances (tree models) or absolute coefficients (linear models). Ensembles: averaged."""
    totals: dict[str, float] = {}
    pipes = pipelines_in(est)
    used = 0
    for pipe in pipes:
        model = pipe.named_steps["model"]
        try:
            names = pipe.named_steps["preprocess"].get_feature_names_out()
        except Exception:
            continue
        if hasattr(model, "feature_importances_"):
            values = np.asarray(model.feature_importances_, dtype=float)
        elif hasattr(model, "coef_"):
            coef = np.asarray(model.coef_)
            values = np.abs(coef).mean(axis=0) if coef.ndim > 1 else np.abs(coef)
        else:
            continue
        if values.sum() > 0:
            values = values / values.sum()  # normalise so ensemble members are comparable
        for n, v in zip(names, values):
            totals[str(n)] = totals.get(str(n), 0.0) + float(v)
        used += 1
    if not used:
        return []
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
    return [{"feature": n, "importance": v / used} for n, v in ranked]
