"""Metrics and primary-metric selection."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)

HIGHER_IS_BETTER = {
    "accuracy": True, "balanced_accuracy": True, "precision": True, "recall": True,
    "f1": True, "roc_auc": True, "r2": True, "mae": False, "rmse": False,
}
CLASSIFICATION_METRICS = ["accuracy", "balanced_accuracy", "precision", "recall", "f1", "roc_auc"]
REGRESSION_METRICS = ["mae", "rmse", "r2"]
IMBALANCE_THRESHOLD = 0.35  # minority class share below this counts as imbalanced (e.g. churn at 26%)


def minority_share(y) -> float:
    _, counts = np.unique(np.asarray(y), return_counts=True)
    return float(counts.min() / counts.sum())


def choose_primary_metric(task: str, y, n_classes: int | None = None) -> tuple[str, str]:
    """Return (metric, reason)."""
    if task == "regression":
        return "rmse", "RMSE is in the target's own units and penalises large errors."
    if minority_share(y) < IMBALANCE_THRESHOLD:
        avg = "binary F1 on the positive class" if n_classes == 2 else "macro-averaged F1"
        return "f1", f"Classes are imbalanced (minority share {minority_share(y):.1%}), so accuracy is misleading; using {avg}."
    return "accuracy", "Classes are reasonably balanced, so accuracy is a fair summary."


def sklearn_scorer(metric: str, n_classes: int | None = None) -> str:
    """Scorer name for cross_validate. Error metrics are negated by sklearn."""
    multiclass = n_classes is not None and n_classes > 2
    return {
        "accuracy": "accuracy",
        "balanced_accuracy": "balanced_accuracy",
        "precision": "precision_macro" if multiclass else "precision",
        "recall": "recall_macro" if multiclass else "recall",
        "f1": "f1_macro" if multiclass else "f1",
        "roc_auc": "roc_auc_ovr" if multiclass else "roc_auc",
        "rmse": "neg_root_mean_squared_error",
        "mae": "neg_mean_absolute_error",
        "r2": "r2",
    }[metric]


def scorer_sign(metric: str) -> int:
    return 1 if HIGHER_IS_BETTER[metric] else -1


def compute_metrics(task: str, y_true, y_pred, y_proba=None, n_classes: int | None = None) -> dict:
    if task == "regression":
        return {
            "mae": float(mean_absolute_error(y_true, y_pred)),
            "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
            "r2": float(r2_score(y_true, y_pred)),
        }
    avg = "binary" if n_classes == 2 else "macro"
    metrics = {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, average=avg, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, average=avg, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, average=avg, zero_division=0)),
    }
    if y_proba is not None:
        try:
            if n_classes == 2:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_proba[:, 1]))
            else:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_proba, multi_class="ovr", average="macro"))
        except ValueError:
            pass
    return metrics


def better(metric: str, a: float, b: float) -> bool:
    """True if score a is better than score b."""
    return a > b if HIGHER_IS_BETTER[metric] else a < b
