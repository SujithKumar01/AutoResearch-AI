"""Missing-value imputation chosen per column, from that column's situation.

The decision is made inside `fit`, i.e. on the training data (or training fold) only, so the
test set never influences which method is used or what values are filled in.

When each method is used (strategy="auto")
-------------------------------------------
For each numeric column with gaps, the imputer first measures how well the OTHER numeric columns
predict it (3-fold CV R² of a linear model and of a small tree model, on observed training rows):

  predictability                        situation                                   method
  best R² < 0.2                         < 5% missing, |skew| <= 1                    MEAN
  best R² < 0.2                         < 5% missing, skewed (|skew| > 1)            MEDIAN
  best R² < 0.2                         >= 5% missing                                MEDIAN + "was missing" flag
  R² >= 0.2, tree no better than linear relationship is linear                      MICE (chained Bayesian ridge)
  R² >= 0.2, tree beats linear by 0.1+  non-linear, moderate (R² < 0.6), <= 20k rows KNN (5 most similar rows)
  R² >= 0.2, tree beats linear by 0.1+  non-linear and strong, or > 20k rows         MODEL-BASED (chained extra trees)
  no missing values                     -                                            median kept as a safety net

Categorical columns
  < 5% missing                          -                                            MODE (most frequent category)
  >= 5% missing                         missingness itself may carry information     ADD A "Missing" CATEGORY

Why measure predictability instead of using a fixed "few gaps -> mean" rule: in tests on Wine Quality
(reports/imputation_study.md) pH with only 2% gaps was filled twice as accurately by MICE as by the
mean, because pH is predictable from several columns together even though no single correlation is
strong. When a column is NOT predictable, mean/median is as good as anything and far cheaper.

Every numeric column with >= 5% missing also gets a 0/1 "<column>_was_missing" feature, because
the fact that a value is missing is often predictive in itself (e.g. income left blank).

Notes
- KNN compares whole rows, so it is skipped above 20,000 rows (cost grows with rows²).
- MICE models each column as a linear function of the others; the model-based variant uses
  extra-trees, which also captures curves and interactions but is slower.
- Predictors for KNN/MICE/model-based imputation are the other numeric columns (scaled).
- Thresholds are constants at the top of this file, so they can be tuned and reported.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.experimental import enable_iterative_imputer  # noqa: F401  (enables IterativeImputer)
from sklearn.impute import IterativeImputer, KNNImputer
from sklearn.linear_model import BayesianRidge, RidgeCV
from sklearn.model_selection import KFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

LOW_MISSING = 0.05  # below this, a column has "few gaps"
PREDICTABLE = 0.20  # R² from other columns needed before a model-based method is worth it
STRONG_FIT = 0.60  # non-linear and at least this predictable -> model-based instead of KNN
NONLINEAR_GAP = 0.10  # tree R² must beat linear R² by this much to count as non-linear
KNN_MAX_ROWS = 20_000  # KNN compares whole rows; too slow above this
PREDICTABILITY_ROWS = 2_000  # rows sampled for the predictability test

NUMERIC_METHODS = ["auto", "mean", "median", "knn", "mice", "model"]
CATEGORICAL_METHODS = ["auto", "mode", "missing_category"]
METHOD_LABELS = {
    "mean": "Mean", "median": "Median", "knn": "KNN", "mice": "MICE", "model": "Model-based (extra trees)",
    "mode": "Mode (most frequent)", "missing_category": "'Missing' category", "none": "None needed",
}
MISSING_LABEL = "Missing"


def predictability(X: pd.DataFrame, col: str, seed: int = 0) -> tuple[float, float]:
    """(linear R², tree R²) for predicting `col` from the other numeric columns, observed rows only."""
    observed = X[X[col].notna()]
    others = observed.drop(columns=[col])
    if others.shape[1] == 0 or len(observed) < 50:
        return 0.0, 0.0
    if len(observed) > PREDICTABILITY_ROWS:
        observed = observed.sample(PREDICTABILITY_ROWS, random_state=seed)
        others = observed.drop(columns=[col])
    y = observed[col].to_numpy(dtype=float)
    Xo = others.fillna(others.median()).fillna(0.0).to_numpy(dtype=float)
    cv = KFold(3, shuffle=True, random_state=seed)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        lin = cross_val_score(make_pipeline(StandardScaler(), RidgeCV()), Xo, y, cv=cv, scoring="r2").mean()
        tree = cross_val_score(
            ExtraTreesRegressor(n_estimators=30, max_depth=10, min_samples_leaf=3, random_state=seed, n_jobs=1),
            Xo, y, cv=cv, scoring="r2",
        ).mean()
    return float(max(lin, 0.0)), float(max(tree, 0.0))


def choose_numeric_method(X: pd.DataFrame, col: str, seed: int = 0) -> tuple[str, str]:
    s = X[col]
    rate = float(s.isna().mean())
    if rate == 0:
        return "median", "no gaps in training data (median kept as a safety net)"
    lin, tree = predictability(X, col, seed)
    best = max(lin, tree)
    fit = f"other columns predict it with R² {best:.2f} (linear {lin:.2f}, trees {tree:.2f})"
    if best < PREDICTABLE:
        if rate >= LOW_MISSING:
            return "median", f"{rate:.0%} missing; not predictable ({fit}): median + 'was missing' flag"
        skew = float(s.skew()) if s.notna().sum() > 2 else 0.0
        if abs(skew) > 1:
            return "median", f"{rate:.1%} missing; not predictable ({fit}); skewed (skew {skew:+.1f}): median"
        return "mean", f"{rate:.1%} missing; not predictable ({fit}); symmetric (skew {skew:+.1f}): mean"
    if tree - lin < NONLINEAR_GAP:
        return "mice", f"{rate:.1%} missing; linear relationship, {fit}: MICE"
    if best < STRONG_FIT and len(X) <= KNN_MAX_ROWS:
        return "knn", f"{rate:.1%} missing; moderate non-linear relationship, {fit}: KNN (similar rows)"
    return "model", f"{rate:.1%} missing; strong non-linear relationship, {fit}: model-based"


def choose_categorical_method(s: pd.Series) -> tuple[str, str]:
    rate = float(s.isna().mean())
    if rate == 0:
        return "mode", "no gaps in training data (mode kept as a safety net)"
    if rate < LOW_MISSING:
        return "mode", f"few gaps ({rate:.1%}): most frequent category"
    return "missing_category", f"{rate:.0%} missing: kept as its own '{MISSING_LABEL}' category (missingness may be informative)"


class NumericImputer(TransformerMixin, BaseEstimator):
    """Per-column numeric imputation. strategy: auto | mean | median | knn | mice | model."""

    def __init__(self, strategy: str = "auto", overrides: dict | None = None, random_state: int = 0):
        self.strategy = strategy
        self.overrides = overrides
        self.random_state = random_state

    def fit(self, X, y=None):
        X = self._frame(X, fitting=True)
        overrides = self.overrides or {}
        self.decisions_ = {}
        for c in X.columns:
            rate = float(X[c].isna().mean())
            if c in overrides and overrides[c] in NUMERIC_METHODS[1:]:
                method, reason = overrides[c], "set by user"
            elif self.strategy != "auto":
                method, reason = self.strategy, "chosen in settings for all numeric columns"
            else:
                method, reason = choose_numeric_method(X, c, self.random_state)
            if method == "knn" and len(X) > KNN_MAX_ROWS and c not in overrides:
                method, reason = "mice", reason + f"; KNN too slow above {KNN_MAX_ROWS:,} rows, MICE used"
            self.decisions_[c] = {"method": method if rate else "none", "fit_method": method,
                                  "reason": reason, "missing_pct": round(100 * rate, 2)}

        self.fill_ = {"mean": X.mean().fillna(0.0), "median": X.median().fillna(0.0)}
        methods = {d["fit_method"] for c, d in self.decisions_.items() if X[c].isna().any()}
        self.scaler_ = StandardScaler().fit(X)  # ignores NaN when fitting
        Xs = self.scaler_.transform(X)
        self.imputers_ = {}
        warnings.filterwarnings("ignore", category=ConvergenceWarning, module="sklearn.impute")
        if "knn" in methods:
            self.imputers_["knn"] = KNNImputer(n_neighbors=5, keep_empty_features=True).fit(Xs)
        if "mice" in methods:
            self.imputers_["mice"] = IterativeImputer(
                estimator=BayesianRidge(), max_iter=10, random_state=self.random_state, keep_empty_features=True,
            ).fit(Xs)
        if "model" in methods:
            self.imputers_["model"] = IterativeImputer(
                estimator=ExtraTreesRegressor(n_estimators=30, max_depth=10, min_samples_leaf=3,
                                              random_state=self.random_state, n_jobs=1),
                max_iter=5, random_state=self.random_state, keep_empty_features=True,
            ).fit(Xs)
        self.indicator_columns_ = [c for c in X.columns if X[c].isna().mean() >= LOW_MISSING]
        return self

    def transform(self, X):
        X = self._frame(X)
        out = X.copy()
        if X.isna().any().any():
            Xs = self.scaler_.transform(X)
            model_output = {}
            for i, c in enumerate(X.columns):
                if not X[c].isna().any():
                    continue
                method = self.decisions_[c]["fit_method"]
                if method in ("mean", "median") or method not in self.imputers_:
                    fill = self.fill_["median" if method not in ("mean", "median") else method][c]
                    out[c] = X[c].fillna(fill)
                    continue
                if method not in model_output:
                    model_output[method] = self.imputers_[method].transform(Xs)
                restored = model_output[method][:, i] * self.scaler_.scale_[i] + np.nan_to_num(self.scaler_.mean_[i])
                out[c] = X[c].where(X[c].notna(), restored)
            out = out.fillna(self.fill_["median"])  # anything still missing (e.g. column empty in training)
        flags = X[self.indicator_columns_].isna().astype(float).to_numpy()
        return np.hstack([out.to_numpy(dtype=float), flags])

    def get_feature_names_out(self, input_features=None):
        return np.array(list(self.feature_names_in_) + [f"{c}_was_missing" for c in self.indicator_columns_], dtype=object)

    def _frame(self, X, fitting: bool = False) -> pd.DataFrame:
        if fitting:
            cols = list(X.columns) if hasattr(X, "columns") else [f"x{i}" for i in range(np.asarray(X).shape[1])]
            self.feature_names_in_ = np.array(cols, dtype=object)
            self.n_features_in_ = len(cols)
        return pd.DataFrame(np.asarray(X, dtype=float), columns=self.feature_names_in_)


class CategoricalImputer(TransformerMixin, BaseEstimator):
    """Per-column categorical imputation. strategy: auto | mode | missing_category."""

    def __init__(self, strategy: str = "auto", overrides: dict | None = None):
        self.strategy = strategy
        self.overrides = overrides

    def fit(self, X, y=None):
        X = pd.DataFrame(X).copy()
        if not hasattr(X, "columns") or all(isinstance(c, int) for c in X.columns):
            X.columns = [f"x{i}" for i in range(X.shape[1])]
        self.feature_names_in_ = np.array(list(X.columns), dtype=object)
        self.n_features_in_ = X.shape[1]
        overrides = self.overrides or {}
        self.decisions_, self.fill_ = {}, {}
        for c in X.columns:
            rate = float(X[c].isna().mean())
            if c in overrides and overrides[c] in CATEGORICAL_METHODS[1:]:
                method, reason = overrides[c], "set by user"
            elif self.strategy != "auto":
                method, reason = self.strategy, "chosen in settings for all categorical columns"
            else:
                method, reason = choose_categorical_method(X[c])
            mode = X[c].mode(dropna=True)
            self.fill_[c] = MISSING_LABEL if method == "missing_category" or mode.empty else mode.iloc[0]
            self.decisions_[c] = {"method": method if rate else "none", "fit_method": method,
                                  "reason": reason, "missing_pct": round(100 * rate, 2)}
        return self

    def transform(self, X):
        X = pd.DataFrame(np.asarray(X, dtype=object), columns=self.feature_names_in_)
        for c in X.columns:
            X[c] = X[c].where(X[c].notna(), self.fill_[c])
        return X

    def get_feature_names_out(self, input_features=None):
        return self.feature_names_in_.copy()
