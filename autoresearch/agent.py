"""AutoResearchAgent: runs the full workflow from proposal section 6 and records a trace of each stage.

Every decision is deterministic and rule-based, so it can be checked and repeated. The trace
shows which stages ran automatically and where user input was needed (research question 1).
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.preprocessing import LabelEncoder

from autoresearch import reliability as rel
from autoresearch.config import ExperimentConfig
from autoresearch.evaluation import HIGHER_IS_BETTER, IMBALANCE_THRESHOLD, choose_primary_metric, minority_share
from autoresearch.preprocessing import describe_preprocessing, imputation_summary, plan_features
from autoresearch.profiler import detect_task, prepare_dataframe, profile_dataset
from autoresearch.report import build_report
from autoresearch.runner import RunOutput, feature_importance, run_experiments
from autoresearch.tracking import ExperimentTracker, dataset_fingerprint, environment_info, log_to_mlflow


@dataclass
class ExperimentOutcome:
    run_id: str
    created_at: str
    config: dict
    profile: dict
    task: dict
    primary_metric: str
    primary_metric_reason: str
    feature_plan: dict
    preprocessing_steps: list[str]
    results: list[dict]
    best_model: str
    checks: list[dict]
    leakage_scores: list[dict]
    feature_importance: list[dict]
    imputation: list[dict]
    trace: list[dict]
    environment: dict
    dataset_fingerprint: str
    rows_used: int
    stratified: bool
    summary: str
    class_labels: list[str] | None = None
    predictions: dict = field(default_factory=dict)  # best model: y_true / y_pred on the test set
    report_markdown: str = ""
    run_dir: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


class AutoResearchAgent:
    def __init__(self, config: ExperimentConfig, progress: Callable[[str, float], None] | None = None):
        self.config = config
        self.progress = progress or (lambda msg, frac: None)
        self.trace: list[dict] = []

    @contextmanager
    def _stage(self, name: str):
        entry = {"stage": name, "status": "running", "seconds": 0.0, "notes": ""}
        self.trace.append(entry)
        start = time.perf_counter()
        try:
            yield entry
            entry["status"] = "done" if entry["status"] == "running" else entry["status"]
        except Exception as exc:
            entry["status"] = "error"
            entry["notes"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            entry["seconds"] = round(time.perf_counter() - start, 3)

    def run(self, df: pd.DataFrame) -> ExperimentOutcome:
        cfg = self.config
        if cfg.target not in df.columns:
            raise ValueError(f"Target column `{cfg.target}` not found in the dataset.")
        tracker = ExperimentTracker(cfg.output_dir, cfg.dataset_name)
        checks: list[rel.CheckResult] = []

        # 1-2. Analyse dataset structure and quality
        with self._stage("Dataset analysis") as st:
            self.progress("Analysing dataset", 0.02)
            fingerprint = dataset_fingerprint(df)
            df, conversions = prepare_dataframe(df, cfg.target)
            profile = profile_dataset(df, conversions)
            n_total = len(df)
            df = df[df[cfg.target].notna()]
            checks.append(rel.check_missing_target(n_total - len(df), n_total))
            if cfg.max_rows and len(df) > cfg.max_rows:
                df = df.sample(n=cfg.max_rows, random_state=cfg.random_seed)
            fixed = f" Repaired types in {len({c['column'] for c in conversions})} column(s)." if conversions else ""
            st["notes"] = f"{profile['n_rows']} rows, {profile['n_columns']} columns; using {len(df)} rows.{fixed}"

        # 3. Identify the task
        with self._stage("Task identification") as st:
            detection = detect_task(df[cfg.target])
            if cfg.task and cfg.task != detection.task:
                st["status"] = "user override"
                st["notes"] = f"Detected {detection.task}; user chose {cfg.task}."
                detection.task, detection.confidence = cfg.task, "user override"
            else:
                st["notes"] = f"{detection.task} ({detection.confidence} confidence)."
            task = detection.task

        # Encode target
        class_labels = None
        y_raw = df[cfg.target]
        if task == "classification":
            enc = LabelEncoder()
            y = enc.fit_transform(y_raw.astype(str))
            class_labels = [str(c) for c in enc.classes_]
            detection.n_classes = len(class_labels)
        else:
            y = pd.to_numeric(y_raw, errors="raise").to_numpy(dtype=float)
        n_classes = detection.n_classes

        # 4. Preprocessing plan
        with self._stage("Preprocessing plan") as st:
            plan = plan_features(profile, cfg.target, cfg.drop_columns, cfg.categorical_columns, cfg.numeric_columns)
            plan.imputation, plan.cat_imputation = cfg.imputation, cfg.cat_imputation
            plan.imputation_overrides, plan.seed = dict(cfg.imputation_overrides), cfg.random_seed
            if plan.overrides:
                st["status"] = "user override"
            X = df[plan.features].copy()
            for c in plan.categorical:
                # Strings only (mixed types break the encoder); missing values stay missing.
                X[c] = X[c].astype(str).where(X[c].notna(), np.nan).astype("object")
            steps = describe_preprocessing(plan)
            checks += [
                rel.check_target_not_in_features(plan, cfg.target),
                rel.check_dropped_columns(plan),
                rel.check_dataset_size(len(X), len(plan.features)),
            ]
            balance = rel.check_class_balance(task, y)
            if balance:
                checks.append(balance)
            st["notes"] = f"{len(plan.numeric)} numeric, {len(plan.categorical)} categorical, {len(plan.dropped)} dropped."

        # 5. Choose metric
        with self._stage("Metric selection") as st:
            if cfg.primary_metric:
                primary, reason = cfg.primary_metric, "Chosen by the user."
                st["status"] = "user override"
            else:
                primary, reason = choose_primary_metric(task, y, n_classes)
            checks.append(rel.check_metric_appropriate(task, primary, y))
            st["notes"] = f"{primary}: {reason}"

        # Pre-training leakage scan
        leakage_scores: list[dict] = []
        if cfg.leakage_scan:
            with self._stage("Leakage scan") as st:
                self.progress("Scanning for leaking columns", 0.06)
                result, leakage_scores = rel.scan_single_feature_leakage(X, y, plan, task, cfg.random_seed, n_classes)
                checks.append(result)
                st["notes"] = result.status.upper()

        # 6-7. Run and evaluate experiments
        with self._stage("Experiments") as st:
            out: RunOutput = run_experiments(
                X, y, task, plan, primary,
                seed=cfg.random_seed, test_size=cfg.test_size, cv_folds=cfg.cv_folds,
                n_repeats=cfg.n_repeats, model_names=cfg.models, n_classes=n_classes,
                tune=cfg.tune, n_iter=cfg.n_iter, ensemble=cfg.ensemble, tune_threshold=cfg.tune_threshold,
                imbalance=cfg.imbalance if minority_share(y) < IMBALANCE_THRESHOLD else "none",
                progress=lambda m, f: self.progress(m, 0.1 + 0.8 * f),
            )
            tuning = f"tuned ({cfg.n_iter} settings each)" if cfg.tune else "default settings"
            st["notes"] = f"{len(out.results)} models, {tuning}, {cfg.cv_folds}-fold CV, {cfg.n_repeats} repeats."

        # 8. Reliability and reproducibility checks
        with self._stage("Reliability checks") as st:
            self.progress("Running reliability checks", 0.92)
            res = out.results
            checks += [
                rel.check_split(out.X_train, out.X_test),
                *(c for c in [rel.check_stratification(task, out.y_train, out.y_test, out.stratified)] if c),
                rel.check_duplicate_overlap(out.X_train, out.X_test),
                rel.check_pipeline_preprocessing(out.best_pipeline),
                rel.check_selection_on_training_data(cfg.tune, cfg.ensemble, out.threshold),
                *(c for c in [rel.check_resampling(res, out.balancing)] if c),
                rel.check_beats_baseline(res, primary, out.best_model),
                rel.check_overfitting(res, primary, out.best_model),
                rel.check_cv_vs_test(res, primary, out.best_model),
                rel.check_same_seed(out.same_seed_identical, out.best_model),
                rel.check_stability(res, primary, out.best_model),
            ]
            counts = {s: sum(c.status == s for c in checks) for s in ("pass", "warn", "fail")}
            st["notes"] = f"{counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail."

        # 9. Compare results
        with self._stage("Model comparison") as st:
            reverse = HIGHER_IS_BETTER[primary]
            ordered = sorted(res, key=lambda r: r.cv_mean, reverse=reverse)
            importance = feature_importance(out.best_pipeline)
            imputation = imputation_summary(out.best_pipeline)
            st["notes"] = f"Best by CV {primary}: {out.best_model}."

        # 10. Report + tracking
        with self._stage("Report generation") as st:
            self.progress("Writing report", 0.97)
            result_dicts = [r.to_dict() for r in ordered]
            outcome = ExperimentOutcome(
                run_id=tracker.run_id,
                created_at=datetime.now().isoformat(timespec="seconds"),
                config=cfg.to_dict(),
                profile=profile,
                task=detection.to_dict(),
                primary_metric=primary,
                primary_metric_reason=reason,
                feature_plan=plan.to_dict(),
                preprocessing_steps=steps,
                results=result_dicts,
                best_model=out.best_model,
                checks=[c.to_dict() for c in checks],
                leakage_scores=leakage_scores,
                feature_importance=importance,
                imputation=imputation,
                trace=self.trace,
                environment=environment_info(),
                dataset_fingerprint=fingerprint,
                rows_used=len(df),
                stratified=out.stratified,
                summary="",
                class_labels=class_labels,
                predictions={"y_true": out.y_test.tolist(), "y_pred": out.best_test_pred.tolist()},
                run_dir=str(tracker.dir),
            )
            outcome.summary = summarise(outcome)
            st["notes"] = f"Saved to {tracker.dir.name}/"
            st["status"] = "done"
            outcome.report_markdown = build_report(outcome.to_dict())

            tracker.log_json("config", cfg.to_dict())
            tracker.log_json("results", {k: v for k, v in outcome.to_dict().items() if k not in {"report_markdown", "predictions"}})
            tracker.log_json("checks", outcome.checks)
            tracker.log_text("report.md", outcome.report_markdown)
            if cfg.use_mlflow:
                log_to_mlflow(tracker.run_id, cfg.to_dict(), result_dicts, primary)

        self.progress("Done", 1.0)
        return outcome


def summarise(o: ExperimentOutcome) -> str:
    """Plain-language summary of the run, built from the results (no free-form generation)."""
    primary = o.primary_metric
    best = next(r for r in o.results if r["name"] == o.best_model)
    runner_up = next((r for r in o.results if r["name"] != o.best_model), None)
    fails = [c["name"] for c in o.checks if c["status"] == "fail"]
    warns = [c["name"] for c in o.checks if c["status"] == "warn"]

    parts = [
        f"AutoResearch AI treated this as a **{o.task['task']}** problem with target `{o.config['target']}` "
        f"and compared {len(o.results)} models using `{primary}`.",
        f"**{o.best_model}** performed best in cross-validation ({primary} = {best['cv_mean']:.4f} ± {best['cv_std']:.4f}) "
        f"and scored {best['test_metrics'].get(primary, float('nan')):.4f} on the held-out test set.",
    ]
    if runner_up:
        parts.append(f"The next best was {runner_up['name']} ({primary} = {runner_up['cv_mean']:.4f}).")
    if fails:
        parts.append(f"**Reliability problems found:** {', '.join(fails)}. Treat these results with caution until they are fixed.")
    elif warns:
        parts.append(f"No check failed; {len(warns)} warning(s) need a look: {', '.join(warns)}.")
    else:
        parts.append("All reliability and reproducibility checks passed.")
    return " ".join(parts)
