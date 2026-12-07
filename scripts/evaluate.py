"""Evaluation experiments for the research questions (proposal section 13).

  RQ2  automated workflow vs conventional workflow (baseline/conventional_workflow.py)
  RQ3  do the reliability checks catch known, deliberately injected problems?
       - target copy column, noisy target proxy, train/test duplicates
       - leaky protocol demo: feature selection before splitting on pure-noise data
       - known semantic leak: `duration` in Bank Marketing
  Consistency: same-seed runs give identical results; different seeds show the spread.

Writes reports/evaluation_results.json and reports/evaluation_summary.md.

  python scripts/evaluate.py            # full
  python scripts/evaluate.py --quick    # smaller samples, for a fast check
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autoresearch import AutoResearchAgent, ExperimentConfig  # noqa: E402
from baseline.conventional_workflow import bank_marketing, wine_quality  # noqa: E402

RAW = ROOT / "data" / "raw"
TMP = Path(tempfile.mkdtemp(prefix="autoresearch-eval-"))


def run_agent(df, target, name, **kw):
    cfg = ExperimentConfig(target=target, dataset_name=name, output_dir=str(TMP), **kw)
    return AutoResearchAgent(cfg).run(df)


def check(outcome, check_name):
    return next((c for c in outcome.checks if c["name"] == check_name), {"status": "missing", "message": ""})


def rq2(bank, wine, quick):
    print("RQ2: automated vs conventional")
    kw = {"n_repeats": 1 if quick else 3, "max_rows": 10_000 if quick else 50_000}
    auto_bank = run_agent(bank, "y", "bank", **kw)
    auto_wine = run_agent(wine, "quality", "wine", **kw)
    conv = {"bank_marketing": bank_marketing(), "wine_quality": wine_quality()}

    def table(outcome):
        return {r["name"]: {**r["test_metrics"], "cv_mean": r["cv_mean"], "cv_std": r["cv_std"]} for r in outcome.results}

    return {
        "bank_marketing": {"automated": table(auto_bank), "best": auto_bank.best_model, "conventional": conv["bank_marketing"],
                           "automated_checks": {c["name"]: c["status"] for c in auto_bank.checks}},
        "wine_quality": {"automated": table(auto_wine), "best": auto_wine.best_model, "conventional": conv["wine_quality"],
                         "automated_checks": {c["name"]: c["status"] for c in auto_wine.checks}},
    }


def rq3(bank, wine, quick):
    print("RQ3: injected reliability problems")
    rng = np.random.RandomState(0)
    # These scenarios test the checks, not the scores, so tuning is off to keep them fast.
    kw = {"n_repeats": 0, "cv_folds": 3, "tune": False, "ensemble": False,
          "models": ["Logistic Regression", "Linear Regression", "Random Forest"]}
    bank_s = bank.sample(n=5000 if quick else 15_000, random_state=0).reset_index(drop=True)
    wine_s = wine.copy()
    results = {}

    # 1. Exact copy of the target
    d = bank_s.copy()
    d["leak_copy"] = d["y"]
    o = run_agent(d, "y", "inject-copy", **kw)
    results["target_copy_bank"] = {"expected": "fail", **check(o, "Single-feature leakage scan")}

    # 2. Noisy proxy of a regression target
    d = wine_s.copy()
    d["leak_proxy"] = d["quality"] + rng.normal(0, 0.05, len(d))
    o = run_agent(d, "quality", "inject-proxy", **kw)
    results["noisy_proxy_wine"] = {"expected": "fail", **check(o, "Single-feature leakage scan")}

    # 3. Duplicated rows that straddle the train/test split
    d = pd.concat([bank_s, bank_s.sample(frac=0.3, random_state=1)], ignore_index=True)
    o = run_agent(d, "y", "inject-dupes", **kw)
    results["duplicates_bank"] = {"expected": "warn", **check(o, "Duplicate rows across train/test")}

    # 4. Clean control: no injected problem, leakage scan should pass
    o = run_agent(wine_s, "quality", "control", **kw)
    results["clean_control_wine"] = {"expected": "pass", **check(o, "Single-feature leakage scan")}

    # 5. Known semantic leak: `duration` is only known after the call (UCI documentation)
    with_dur = run_agent(bank_s, "y", "bank-with-duration", **kw)
    without_dur = run_agent(bank_s, "y", "bank-without-duration", drop_columns=["duration"], **kw)
    best_with = next(r for r in with_dur.results if r["name"] == with_dur.best_model)
    best_without = next(r for r in without_dur.results if r["name"] == without_dur.best_model)
    dur_score = next((s for s in with_dur.leakage_scores if s["feature"] == "duration"), None)
    results["duration_semantic_leak"] = {
        "scan_status": check(with_dur, "Single-feature leakage scan")["status"],
        "duration_single_feature": dur_score,
        "f1_with_duration": best_with["test_metrics"]["f1"],
        "f1_without_duration": best_without["test_metrics"]["f1"],
        "note": "Statistical scan cannot know a column is post-outcome; the user must exclude it (documented limitation).",
    }

    # 6. Leaky protocol demo on pure noise: selecting features before CV inflates the score.
    noise_rng = np.random.RandomState(42)
    Xn = noise_rng.normal(size=(200, 5000))
    yn = noise_rng.randint(0, 2, 200)
    cv = StratifiedKFold(5, shuffle=True, random_state=0)
    leaky_X = SelectKBest(f_classif, k=20).fit_transform(Xn, yn)
    leaky = cross_val_score(LogisticRegression(max_iter=1000), leaky_X, yn, cv=cv).mean()
    safe_pipe = Pipeline([("select", SelectKBest(f_classif, k=20)), ("model", LogisticRegression(max_iter=1000))])
    safe = cross_val_score(safe_pipe, Xn, yn, cv=cv).mean()
    results["leaky_protocol_demo"] = {
        "accuracy_selection_before_cv": float(leaky),
        "accuracy_selection_inside_pipeline": float(safe),
        "true_accuracy_expected": 0.5,
    }
    return results


def consistency(wine):
    print("Consistency: repeated runs")
    kw = {"n_repeats": 0, "cv_folds": 3, "n_iter": 5, "models": ["Linear Regression", "Random Forest"]}
    same = [run_agent(wine, "quality", f"seed42-{i}", random_seed=42, **kw) for i in range(2)]
    diff = [run_agent(wine, "quality", f"seed{s}", random_seed=s, **kw) for s in (1, 2, 3)]

    def best_rmse(o):
        return next(r for r in o.results if r["name"] == o.best_model)["test_metrics"]["rmse"]

    return {
        "same_seed_identical": abs(best_rmse(same[0]) - best_rmse(same[1])) < 1e-9 and same[0].best_model == same[1].best_model,
        "same_seed_rmse": [best_rmse(o) for o in same],
        "different_seed_rmse": [best_rmse(o) for o in diff],
        "different_seed_best_models": [o.best_model for o in diff],
    }


def write_summary(res: dict) -> str:
    L = ["# AutoResearch AI evaluation results", "", "Generated by `scripts/evaluate.py`.", "", "## RQ2: automated vs conventional", ""]
    for ds, metric_list in (("bank_marketing", ["accuracy", "f1"]), ("wine_quality", ["mae", "rmse", "r2"])):
        r = res["rq2"][ds]
        L += [f"### {ds}", "", "| Workflow | Model | " + " | ".join(metric_list) + " |", "|---|---|" + "---|" * len(metric_list)]
        for name, m in r["conventional"].items():
            L.append(f"| Conventional | {name} | " + " | ".join(f"{m[k]:.4f}" for k in metric_list) + " |")
        for name, m in r["automated"].items():
            star = " (selected)" if name == r["best"] else ""
            L.append(f"| AutoResearch | {name}{star} | " + " | ".join(f"{m.get(k, float('nan')):.4f}" for k in metric_list) + " |")
        L.append("")
    L += ["## RQ3: injected problems", "", "| Scenario | Expected | Got | Detail |", "|---|---|---|---|"]
    for k, v in res["rq3"].items():
        if "expected" in v:
            L.append(f"| {k} | {v['expected']} | {v['status']} | {v['message']} |")
    d = res["rq3"]["duration_semantic_leak"]
    L += [
        "", f"**Known semantic leak (`duration`):** scan status `{d['scan_status']}`; best F1 with duration "
        f"{d['f1_with_duration']:.4f} vs without {d['f1_without_duration']:.4f}. {d['note']}",
    ]
    p = res["rq3"]["leaky_protocol_demo"]
    L += [
        "", f"**Leaky protocol on pure noise:** selecting features before CV gives accuracy "
        f"{p['accuracy_selection_before_cv']:.3f}; inside the pipeline {p['accuracy_selection_inside_pipeline']:.3f} "
        "(true value 0.5). This is why AutoResearch keeps all preprocessing inside the Pipeline.",
        "", "## Consistency", "",
        f"- Same seed, two runs identical (within 1e-9): **{res['consistency']['same_seed_identical']}** (RMSE {res['consistency']['same_seed_rmse']})",
        f"- Different seeds RMSE: {[round(x, 4) for x in res['consistency']['different_seed_rmse']]}; best models: {res['consistency']['different_seed_best_models']}",
        "",
    ]
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    if not (RAW / "bank-additional-full.csv").exists():
        sys.exit("Run `python scripts/download_data.py` first.")
    bank = pd.read_csv(RAW / "bank-additional-full.csv", sep=";")
    wine = pd.read_csv(RAW / "winequality-combined.csv")

    res = {"rq2": rq2(bank, wine, args.quick), "rq3": rq3(bank, wine, args.quick), "consistency": consistency(wine)}
    (ROOT / "reports" / "evaluation_results.json").write_text(json.dumps(res, indent=2, default=str))
    summary = write_summary(res)
    (ROOT / "reports" / "evaluation_summary.md").write_text(summary)
    print(summary)
