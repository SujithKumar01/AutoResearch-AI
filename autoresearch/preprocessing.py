"""Leak-safe preprocessing.

All transformations live inside a scikit-learn Pipeline, so imputers, scalers and
encoders are fitted on training folds only and never see test data.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from autoresearch.imputation import METHOD_LABELS, CategoricalImputer, NumericImputer

MAX_CATEGORIES = 30


@dataclass
class FeaturePlan:
    numeric: list[str] = field(default_factory=list)
    categorical: list[str] = field(default_factory=list)
    dropped: dict[str, str] = field(default_factory=dict)  # column -> reason
    overrides: dict[str, str] = field(default_factory=dict)  # column -> user decision
    imputation: str = "auto"  # numeric: auto | mean | median | knn | mice | model
    cat_imputation: str = "auto"  # categorical: auto | mode | missing_category
    imputation_overrides: dict[str, str] = field(default_factory=dict)  # column -> method
    seed: int = 0

    @property
    def features(self) -> list[str]:
        return self.numeric + self.categorical

    def to_dict(self) -> dict:
        return asdict(self)


def plan_features(
    profile: dict,
    target: str,
    drop_columns: list[str] | None = None,
    categorical_columns: list[str] | None = None,
    numeric_columns: list[str] | None = None,
) -> FeaturePlan:
    """Decide how each column is used. User overrides beat automatic detection."""
    drop_columns = set(drop_columns or [])
    force_cat, force_num = set(categorical_columns or []), set(numeric_columns or [])
    plan = FeaturePlan()
    for col in profile["columns"]:
        name, kind = col["column"], col["kind"]
        if name == target:
            continue
        if name in drop_columns:
            plan.dropped[name] = "dropped by user"
            continue
        if name in force_cat:
            kind = "categorical"
            plan.overrides[name] = "categorical (set by user)"
        elif name in force_num:
            if col["dtype"].lower().startswith(("int", "float", "uint")):
                kind = "numeric"
                plan.overrides[name] = "numeric (set by user)"
            else:
                plan.overrides[name] = "numeric override ignored: values are not numbers"

        if kind == "numeric":
            plan.numeric.append(name)
        elif kind in {"categorical", "high_cardinality"}:
            plan.categorical.append(name)
        else:
            plan.dropped[name] = f"{kind} column (not used as a feature)"
    return plan


def build_preprocessor(plan: FeaturePlan) -> ColumnTransformer:
    transformers = []
    if plan.numeric:
        transformers.append(
            (
                "num",
                Pipeline([
                    ("impute", NumericImputer(plan.imputation, plan.imputation_overrides, plan.seed)),
                    ("scale", StandardScaler()),
                ]),
                plan.numeric,
            )
        )
    if plan.categorical:
        transformers.append(
            (
                "cat",
                Pipeline(
                    [
                        ("impute", CategoricalImputer(plan.cat_imputation, plan.imputation_overrides)),
                        (
                            "onehot",
                            OneHotEncoder(
                                handle_unknown="infrequent_if_exist",
                                max_categories=MAX_CATEGORIES,
                                sparse_output=False,
                            ),
                        ),
                    ]
                ),
                plan.categorical,
            )
        )
    if not transformers:
        raise ValueError("No usable feature columns were found.")
    return ColumnTransformer(transformers, remainder="drop")


def describe_preprocessing(plan: FeaturePlan) -> list[str]:
    steps = []
    if plan.numeric:
        how = "chosen per column (see the missing-values table)" if plan.imputation == "auto" else METHOD_LABELS[plan.imputation]
        steps.append(f"{len(plan.numeric)} numeric columns: missing values imputed ({how}), then standard scaling.")
    if plan.categorical:
        steps.append(
            f"{len(plan.categorical)} categorical columns: missing values imputed "
            f"({'chosen per column' if plan.cat_imputation == 'auto' else METHOD_LABELS[plan.cat_imputation]}), then one-hot encoding "
            f"(rare levels grouped, max {MAX_CATEGORIES} per column, unseen levels handled)."
        )
    for col, decision in plan.overrides.items():
        steps.append(f"`{col}`: {decision}.")
    for col, reason in plan.dropped.items():
        steps.append(f"Dropped `{col}`: {reason}.")
    steps.append("All steps run inside a Pipeline, fitted on training data only (prevents leakage).")
    return steps


def imputation_summary(model) -> list[dict]:
    """Per-column imputation decisions from a fitted model (taken from its first pipeline)."""
    from autoresearch.runner import pipelines_in

    pipes = pipelines_in(model)
    if not pipes:
        return []
    ct = pipes[0].named_steps["preprocess"]
    rows = []
    for group, label in (("num", "numeric"), ("cat", "categorical")):
        if group not in ct.named_transformers_:
            continue
        imputer = ct.named_transformers_[group].named_steps["impute"]
        for col, d in imputer.decisions_.items():
            rows.append({
                "column": col, "type": label, "missing_pct": d["missing_pct"],
                "method": METHOD_LABELS[d["method"]], "reason": d["reason"] if d["method"] != "none" else "no missing values",
                "missing_flag": col in getattr(imputer, "indicator_columns_", []),
            })
    rows.sort(key=lambda r: -r["missing_pct"])
    return rows
