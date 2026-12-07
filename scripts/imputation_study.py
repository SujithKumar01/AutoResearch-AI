"""Imputation study: which missing-value method works best in which situation?

Takes the complete Wine Quality data, removes values on purpose (so the true values are known),
then compares every method on:
  1. imputation error per column (RMSE of filled-in values / column std; 1.0 = no better than guessing the mean)
  2. downstream model quality (R² on the held-out test set)

Column situations created:
  density               20% missing, strong linear link to alcohol / sugar      -> MICE expected to win
  free sulfur dioxide   15% missing, strong linear link to total SO2            -> MICE / KNN
  chlorides             12% missing, non-linear link                           -> model-based expected to win
  citric acid           10% missing, moderate links                            -> KNN
  residual sugar         3% missing, skewed                                     -> median
  pH                     2% missing, symmetric                                  -> mean
  sulphates             50% missing (mostly when sulphates are high: MNAR)     -> median + 'was missing' flag
  wine_type             10% missing (categorical)                              -> 'Missing' category

  python scripts/imputation_study.py           -> reports/imputation_study.md
"""

from __future__ import annotations

import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autoresearch import AutoResearchAgent, ExperimentConfig  # noqa: E402
from autoresearch.imputation import NumericImputer  # noqa: E402

warnings.filterwarnings("ignore")
SEED = 7
GAPS = {"density": 0.20, "free sulfur dioxide": 0.15, "chlorides": 0.12, "citric acid": 0.10,
        "residual sugar": 0.03, "pH": 0.02}
METHODS = ["mean", "median", "knn", "mice", "model", "auto"]


def make_gappy(df: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.RandomState(SEED)
    out = df.copy()
    for col, rate in GAPS.items():
        out.loc[rng.rand(len(out)) < rate, col] = np.nan
    # Not-at-random: high sulphate values are more likely to be missing.
    p = np.where(df["sulphates"] > df["sulphates"].median(), 0.75, 0.25)
    out.loc[rng.rand(len(out)) < p, "sulphates"] = np.nan
    out.loc[rng.rand(len(out)) < 0.10, "wine_type"] = np.nan
    return out


def imputation_error(full: pd.DataFrame, gappy: pd.DataFrame) -> pd.DataFrame:
    num_cols = [c for c in full.columns if c not in ("wine_type", "quality")]
    tr, te = train_test_split(np.arange(len(full)), test_size=0.2, random_state=SEED)
    rows = {}
    for method in METHODS:
        imp = NumericImputer(strategy=method, random_state=SEED).fit(gappy.iloc[tr][num_cols])
        filled = imp.transform(gappy.iloc[te][num_cols])[:, : len(num_cols)]
        errs = {}
        for i, c in enumerate(num_cols):
            mask = gappy.iloc[te][c].isna().to_numpy()
            if mask.any():
                truth = full.iloc[te][c].to_numpy()[mask]
                errs[c] = np.sqrt(np.mean((filled[mask, i] - truth) ** 2)) / full[c].std()
        rows[method] = errs
        if method == "auto":
            chosen = {c: d["method"] for c, d in imp.decisions_.items() if d["missing_pct"]}
    table = pd.DataFrame(rows)
    table["auto chose"] = pd.Series(chosen)
    return table


def downstream(gappy: pd.DataFrame) -> pd.DataFrame:
    rows = []
    out_dir = tempfile.mkdtemp(prefix="imp-study-")
    for method in METHODS:
        cfg = ExperimentConfig(
            target="quality", dataset_name=f"impute-{method}", imputation=method, tune=False, ensemble=False,
            n_repeats=0, cv_folds=3, models=["Ridge Regression", "Random Forest"], output_dir=out_dir,
        )
        o = AutoResearchAgent(cfg).run(gappy)
        for r in o.results:
            if r["name"] != "Baseline (dummy)":
                rows.append({"method": method, "model": r["name"], "test R²": r["test_metrics"]["r2"],
                             "test RMSE": r["test_metrics"]["rmse"]})
        print(f"  {method}: done")
    return pd.DataFrame(rows).pivot(index="method", columns="model", values="test R²").loc[METHODS]


if __name__ == "__main__":
    full = pd.read_csv(ROOT / "data" / "raw" / "winequality-combined.csv")
    gappy = make_gappy(full)
    print("Imputation error…")
    err = imputation_error(full, gappy)
    print("Downstream models…")
    r2 = downstream(gappy)
    complete = AutoResearchAgent(ExperimentConfig(
        target="quality", dataset_name="complete", tune=False, ensemble=False, n_repeats=0, cv_folds=3,
        models=["Ridge Regression", "Random Forest"], output_dir=tempfile.mkdtemp())).run(full)
    ref = {r["name"]: r["test_metrics"]["r2"] for r in complete.results}

    num_methods = [m for m in METHODS]
    best = err[num_methods].idxmin(axis=1)
    lines = [
        "# Imputation study (Wine Quality with gaps added on purpose)", "",
        "Generated by `scripts/imputation_study.py`. Values were removed from the complete dataset, so the true",
        "values are known. Imputers were fitted on the training rows and scored on the test rows.", "",
        "## 1. Imputation error per column", "",
        "RMSE of filled-in values divided by the column's standard deviation (lower is better; 1.0 is about",
        "as good as guessing the average).", "",
        "| Column | Missing | " + " | ".join(num_methods) + " | Best | Auto chose |",
        "|---|---|" + "---|" * (len(num_methods) + 2),
    ]
    rates = gappy.isna().mean()
    for col, row in err.iterrows():
        cells = [f"**{row[m]:.2f}**" if m == best[col] else f"{row[m]:.2f}" for m in num_methods]
        lines.append(f"| {col} | {rates[col]:.0%} | " + " | ".join(cells) + f" | {best[col]} | {row['auto chose']} |")
    avg = err[num_methods].mean()
    lines.append("| **Average** | | " + " | ".join(f"**{avg[m]:.2f}**" for m in num_methods) + " | | |")
    lines += ["", "## 2. Model quality after imputation (test R²)", "",
              "| Method | " + " | ".join(r2.columns) + " |", "|---|" + "---|" * len(r2.columns)]
    for m, row in r2.iterrows():
        lines.append(f"| {m} | " + " | ".join(f"{v:.4f}" for v in row) + " |")
    lines.append("| *complete data (no gaps)* | " + " | ".join(f"{ref[c]:.4f}" for c in r2.columns) + " |")
    lines += [
        "", "## Reading the results", "",
        f"- Mean/median average error {avg['mean']:.2f}/{avg['median']:.2f} vs {min(avg['knn'], avg['mice'], avg['model']):.2f}"
        f"–{max(avg['knn'], avg['mice'], avg['model']):.2f} for KNN/MICE/model-based: when other columns can predict a",
        "  column, prediction-based imputation is far more accurate, even for columns with only 2-3% gaps.",
        "- The three prediction-based methods are close to each other; which one wins depends on the column.",
        f"- Auto (average {avg['auto']:.2f}) avoids the big mistake (mean/median on predictable columns) and stays close",
        "  to the best single method, without having to try every method.",
        "- The 47% not-at-random column (sulphates) cannot be recovered by any method (error ≈ 1); the 'was missing'",
        "  flag lets the model still use the fact that it was blank.",
        f"- Final-model R² changes little between methods (Random Forest {r2['Random Forest'].min():.3f}–"
        f"{r2['Random Forest'].max():.3f}) compared with the loss from the gaps themselves (complete data: "
        f"{ref['Random Forest']:.3f}).",
        "",
    ]
    out = ROOT / "reports" / "imputation_study.md"
    out.write_text("\n".join(lines))
    print("\n".join(lines))
