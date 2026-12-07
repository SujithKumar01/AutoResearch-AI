import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import make_classification, make_regression

from autoresearch import AutoResearchAgent, ExperimentConfig
from autoresearch.imputation import CategoricalImputer, NumericImputer
from autoresearch.profiler import detect_task, infer_column_kind, prepare_dataframe, suggest_target


@pytest.fixture
def clf_df():
    X, y = make_classification(n_samples=400, n_features=6, n_informative=4, random_state=0)
    df = pd.DataFrame(X, columns=[f"f{i}" for i in range(6)])
    df["colour"] = np.random.RandomState(0).choice(["red", "green", "blue"], 400)
    df.loc[::17, "f0"] = np.nan
    df["label"] = np.where(y == 1, "yes", "no")
    return df


@pytest.fixture
def reg_df():
    X, y = make_regression(n_samples=400, n_features=5, noise=10, random_state=0)
    df = pd.DataFrame(X, columns=[f"f{i}" for i in range(5)])
    df["price"] = y
    return df


def run(df, target, tmp_path, **kw):
    kw.setdefault("n_iter", 3)
    cfg = ExperimentConfig(target=target, cv_folds=3, n_repeats=1, output_dir=str(tmp_path), **kw)
    return AutoResearchAgent(cfg).run(df)


def status(outcome, name):
    return next(c["status"] for c in outcome.checks if c["name"] == name)


def test_task_detection():
    assert detect_task(pd.Series(["a", "b", "a"])).task == "classification"
    assert detect_task(pd.Series([0, 1, 1, 0])).task == "classification"
    assert detect_task(pd.Series(np.linspace(0, 1, 100))).task == "regression"
    ordinal = detect_task(pd.Series([3, 4, 5, 6, 7] * 20))
    assert ordinal.task == "regression" and ordinal.confidence == "medium"


def test_column_kinds():
    n = 100
    assert infer_column_kind(pd.Series(range(n), name="customer_id"), n)[0] == "id"
    assert infer_column_kind(pd.Series([1] * n), n)[0] == "constant"
    assert infer_column_kind(pd.Series(np.random.rand(n)), n)[0] == "numeric"
    assert infer_column_kind(pd.Series(["a", "b"] * 50), n)[0] == "categorical"
    # 0/1 numeric flag (e.g. SeniorCitizen) is categorical, not continuous
    assert infer_column_kind(pd.Series([0, 1] * 50, name="SeniorCitizen"), n)[0] == "categorical"


def test_type_repairs():
    df = pd.DataFrame({
        "TotalCharges": ["29.85", " ", "1889.5", "108.15"] * 25,   # numbers as text + blanks
        "price": ["$1,200", "$950", "?", "$3,400"] * 25,            # currency + placeholder
        "joined": ["2021-03-04", "2022-11-30", "2020-01-15", "2023-07-01"] * 25,
        "city": ["Leeds", "York", "Hull", "Bath"] * 25,
        "y": ["Yes", "No"] * 50,
    })
    clean, changes = prepare_dataframe(df, "y")
    assert pd.api.types.is_numeric_dtype(clean["TotalCharges"]) and clean["TotalCharges"].isna().sum() == 25
    assert clean["price"].dropna().tolist()[:2] == [1200.0, 950.0]
    assert "joined_year" in clean.columns and "joined" not in clean.columns
    assert clean["city"].dtype == object or pd.api.types.is_string_dtype(clean["city"])
    assert {c["column"] for c in changes} == {"TotalCharges", "price", "joined"}


def test_suggest_target(clf_df):
    assert suggest_target(clf_df) == "label"


def test_classification_end_to_end(clf_df, tmp_path):
    o = run(clf_df, "label", tmp_path)
    assert o.task["task"] == "classification"
    assert o.best_model != "Baseline (dummy)"
    assert status(o, "Train/test separation") == "pass"
    assert status(o, "Same-seed reproducibility") == "pass"
    assert status(o, "Single-feature leakage scan") == "pass"
    assert (tmp_path / o.run_id / "report.md").exists()
    assert (tmp_path / o.run_id / "config.json").exists()


def test_regression_end_to_end(reg_df, tmp_path):
    o = run(reg_df, "price", tmp_path)
    assert o.task["task"] == "regression"
    assert o.primary_metric == "rmse"
    assert status(o, "Beats the dummy baseline") == "pass"


def test_leakage_detected(clf_df, tmp_path):
    clf_df["leak"] = clf_df["label"]
    o = run(clf_df, "label", tmp_path)
    assert status(o, "Single-feature leakage scan") == "fail"


def test_user_drop_and_id_column(clf_df, tmp_path):
    clf_df.insert(0, "row_id", range(len(clf_df)))
    o = run(clf_df, "label", tmp_path, drop_columns=["f5"])
    assert "row_id" in o.feature_plan["dropped"]
    assert "f5" in o.feature_plan["dropped"]


def test_same_config_same_results(reg_df, tmp_path):
    a = run(reg_df, "price", tmp_path / "a")
    b = run(reg_df, "price", tmp_path / "b")
    assert [r["name"] for r in a.results] == [r["name"] for r in b.results]
    for ra, rb in zip(a.results, b.results):
        for k, v in ra["test_metrics"].items():
            assert v == pytest.approx(rb["test_metrics"][k], rel=1e-9)


def test_boosters_add_ensemble_and_threshold(clf_df, tmp_path):
    o = run(clf_df, "label", tmp_path)
    names = [r["name"] for r in o.results]
    assert "Ensemble (top 3)" in names
    assert status(o, "Tuning used training data only") == "pass"
    tuned = [r for r in o.results if r["notes"].startswith("tuned")]
    assert tuned and all(r["params"] for r in tuned)


def test_boosters_can_be_switched_off(reg_df, tmp_path):
    o = run(reg_df, "price", tmp_path, tune=False, ensemble=False, tune_threshold=False)
    assert all(r["notes"] == "default settings" for r in o.results)


@pytest.fixture
def imbalanced_df():
    X, y = make_classification(n_samples=600, n_features=6, n_informative=4, weights=[0.85], random_state=1)
    df = pd.DataFrame(X, columns=[f"f{i}" for i in range(6)])
    df["senior"] = np.random.RandomState(1).randint(0, 2, 600)
    df["churn"] = np.where(y == 1, "Yes", "No")
    return df


def test_smote_forced(imbalanced_df, tmp_path):
    o = run(imbalanced_df, "churn", tmp_path, imbalance="smote", ensemble=False)
    smote = [r["name"] for r in o.results if r["params"].get("balancing") == "SMOTE"]
    assert smote and "Baseline (dummy)" not in smote
    assert status(o, "Oversampling inside training folds") == "pass"


def test_smote_auto_is_compared(imbalanced_df, tmp_path):
    o = run(imbalanced_df, "churn", tmp_path, ensemble=False)
    tuned = [r for r in o.results if r["notes"].startswith("tuned")]
    assert all(r["params"].get("balancing") in {"none", "SMOTE"} for r in tuned)


def test_type_overrides(imbalanced_df, tmp_path):
    assert "senior" in run(imbalanced_df, "churn", tmp_path / "a", tune=False, ensemble=False).feature_plan["categorical"]
    o = run(imbalanced_df, "churn", tmp_path / "b", tune=False, ensemble=False, numeric_columns=["senior"],
            categorical_columns=["f0"])
    assert "senior" in o.feature_plan["numeric"] and "f0" in o.feature_plan["categorical"]


def test_imputation_choices_follow_column_situation():
    rng = np.random.RandomState(0)
    n = 1500
    a = rng.normal(size=n)
    df = pd.DataFrame({
        "a": a,
        "linked": 2 * a + rng.normal(scale=0.2, size=n),          # predictable, linear  -> MICE
        "curve": np.sin(3 * a) + rng.normal(scale=0.05, size=n),   # predictable, non-linear -> KNN / model
        "noise_few": rng.normal(size=n),                           # unpredictable, few gaps -> mean
        "skew_few": rng.exponential(size=n) ** 2,                  # unpredictable, skewed -> median
        "noise_many": rng.normal(size=n),                          # unpredictable, many gaps -> median + flag
    })
    for col, rate in {"linked": 0.2, "curve": 0.2, "noise_few": 0.03, "skew_few": 0.03, "noise_many": 0.3}.items():
        df.loc[rng.rand(n) < rate, col] = np.nan
    imp = NumericImputer(random_state=0).fit(df)
    chosen = {c: d["method"] for c, d in imp.decisions_.items()}
    assert chosen["a"] == "none"
    assert chosen["linked"] == "mice"
    assert chosen["curve"] in {"knn", "model"}
    assert chosen["noise_few"] == "mean"
    assert chosen["skew_few"] == "median"
    assert chosen["noise_many"] == "median" and "noise_many" in imp.indicator_columns_
    out = imp.transform(df)
    assert not np.isnan(out).any() and out.shape[1] == df.shape[1] + len(imp.indicator_columns_)


def test_categorical_imputation_and_overrides():
    cat = pd.DataFrame({"few": ["x", "y", "x"] * 66 + [None, "x"], "many": ["p", None, "q", None] * 50})
    ci = CategoricalImputer().fit(cat)
    assert ci.decisions_["few"]["method"] == "mode" and ci.decisions_["many"]["method"] == "missing_category"
    assert "Missing" in set(ci.transform(cat)["many"])
    forced = CategoricalImputer(overrides={"many": "mode"}).fit(cat)
    assert forced.decisions_["many"]["method"] == "mode"


def test_imputation_end_to_end_reported(clf_df, tmp_path):
    clf_df.loc[::4, "colour"] = None
    o = run(clf_df, "label", tmp_path, ensemble=False, imputation_overrides={"f0": "knn"})
    rows = {r["column"]: r for r in o.imputation}
    assert rows["f0"]["method"] == "KNN" and rows["f0"]["reason"] == "set by user"
    assert rows["colour"]["method"] == "'Missing' category"
    assert (tmp_path / o.run_id / "report.md").read_text().count("### Missing values") == 1
