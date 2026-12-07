"""The controlled candidate model set (proposal section 8) and bounded tuning spaces.

Tuning is a small randomised search over a fixed, documented range for each model, run on
training data only. This keeps the search controlled (proposal §5.2: no unlimited search).
"""

from __future__ import annotations

from scipy.stats import loguniform
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    ExtraTreesClassifier,
    ExtraTreesRegressor,
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LinearRegression, LogisticRegression, Ridge
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

try:  # XGBoost is optional ("if feasible"); on macOS it needs `brew install libomp`.
    from xgboost import XGBClassifier, XGBRegressor

    HAS_XGBOOST = True
except Exception:  # ImportError or XGBoostError when libomp is missing
    HAS_XGBOOST = False

try:
    from lightgbm import LGBMClassifier, LGBMRegressor

    HAS_LIGHTGBM = True
except Exception:
    HAS_LIGHTGBM = False

BASELINE_NAME = "Baseline (dummy)"
ENSEMBLE_NAME = "Ensemble (top 3)"


def get_models(task: str, seed: int, names: list[str] | None = None, n_jobs: int = -1) -> dict:
    if task == "classification":
        models = {
            BASELINE_NAME: DummyClassifier(strategy="most_frequent"),
            "Logistic Regression": LogisticRegression(max_iter=3000, random_state=seed),
            "Decision Tree": DecisionTreeClassifier(random_state=seed),
            "Random Forest": RandomForestClassifier(n_estimators=300, random_state=seed, n_jobs=n_jobs),
            "Extra Trees": ExtraTreesClassifier(n_estimators=300, random_state=seed, n_jobs=n_jobs),
            "Hist Gradient Boosting": HistGradientBoostingClassifier(random_state=seed),
        }
        if HAS_XGBOOST:
            models["XGBoost"] = XGBClassifier(
                n_estimators=300, learning_rate=0.1, max_depth=6, tree_method="hist",
                random_state=seed, n_jobs=n_jobs, verbosity=0,
            )
        if HAS_LIGHTGBM:
            models["LightGBM"] = LGBMClassifier(n_estimators=300, random_state=seed, n_jobs=n_jobs, verbose=-1)
    elif task == "regression":
        models = {
            BASELINE_NAME: DummyRegressor(strategy="mean"),
            "Linear Regression": LinearRegression(),
            "Ridge Regression": Ridge(random_state=seed),
            "Decision Tree": DecisionTreeRegressor(random_state=seed),
            "Random Forest": RandomForestRegressor(n_estimators=300, random_state=seed, n_jobs=n_jobs),
            "Extra Trees": ExtraTreesRegressor(n_estimators=300, random_state=seed, n_jobs=n_jobs),
            "Hist Gradient Boosting": HistGradientBoostingRegressor(random_state=seed),
        }
        if HAS_XGBOOST:
            models["XGBoost"] = XGBRegressor(
                n_estimators=300, learning_rate=0.1, max_depth=6, tree_method="hist",
                random_state=seed, n_jobs=n_jobs, verbosity=0,
            )
        if HAS_LIGHTGBM:
            models["LightGBM"] = LGBMRegressor(n_estimators=300, random_state=seed, n_jobs=n_jobs, verbose=-1)
    else:
        raise ValueError(f"Unknown task: {task}")

    if names:
        # The baseline is always kept: the "beats baseline" check needs it.
        models = {k: v for k, v in models.items() if k in names or k == BASELINE_NAME}
    return models


def available_model_names(task: str) -> list[str]:
    return [n for n in get_models(task, seed=0) if n != BASELINE_NAME]


def search_space(name: str, task: str, class_weights: list | None = None) -> dict:
    """Bounded hyperparameter ranges (keys prefixed for the Pipeline's `model` step).

    class_weights: options to try for models that support class weighting (classification).
    """
    clf = task == "classification"
    class_weights = class_weights or [None]
    cw = {"class_weight": class_weights} if clf else {}
    trees = {
        "max_depth": [None, 8, 12, 16, 24],
        "min_samples_leaf": [1, 2, 4, 8],
        "max_features": ["sqrt", 0.3, 0.5],
        "n_estimators": [200, 300],
    }
    boost = {
        "learning_rate": loguniform(0.02, 0.2),
        "n_estimators": [200, 400, 700],
        "subsample": [0.7, 0.85, 1.0],
        "colsample_bytree": [0.6, 0.8, 1.0],
        "reg_lambda": [0.0, 1.0, 5.0],
    }
    spaces = {
        "Logistic Regression": {"C": loguniform(1e-3, 1e2), **cw},
        "Ridge Regression": {"alpha": loguniform(1e-3, 1e3)},
        "Decision Tree": {
            "max_depth": [3, 5, 8, 12, 16, None],
            "min_samples_leaf": [1, 5, 10, 20, 50],
            **cw,
        },
        "Random Forest": {**trees, **cw},
        "Extra Trees": {**trees, **cw},
        "Hist Gradient Boosting": {
            "learning_rate": loguniform(0.02, 0.2),
            "max_iter": [200, 400, 700],
            "max_leaf_nodes": [15, 31, 63],
            "min_samples_leaf": [10, 20, 50],
            "l2_regularization": [0.0, 0.1, 1.0],
            **cw,
        },
        "XGBoost": {**boost, "max_depth": [3, 4, 6, 8, 10], "min_child_weight": [1, 3, 5]},
        "LightGBM": {
            **boost, "num_leaves": [15, 31, 63, 127], "min_child_samples": [10, 20, 50], "subsample_freq": [1], **cw,
        },
    }
    return {f"model__{k}": v for k, v in spaces.get(name, {}).items()}
