"""Run AutoResearch AI from the command line.

Examples:
  python scripts/run_experiment.py --data data/raw/bank-additional-full.csv --target y
  python scripts/run_experiment.py --data data/raw/winequality-combined.csv --target quality
  python scripts/run_experiment.py --config experiments/<run_id>/config.json --data <same file>   # exact re-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from autoresearch import AutoResearchAgent, ExperimentConfig  # noqa: E402
from autoresearch.data_loader import load_dataset  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", required=True)
    p.add_argument("--config", help="Re-use a saved config.json")
    p.add_argument("--target")
    p.add_argument("--task", choices=["classification", "regression"])
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--cv-folds", type=int, default=5)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--max-rows", type=int, default=50_000)
    p.add_argument("--drop", nargs="*", default=[], help="Columns to exclude")
    p.add_argument("--models", nargs="*", help="Subset of model names")
    p.add_argument("--metric", help="Primary metric (default: chosen automatically)")
    p.add_argument("--mlflow", action="store_true")
    p.add_argument("--no-tune", action="store_true", help="Skip hyperparameter tuning (faster)")
    p.add_argument("--n-iter", type=int, default=15, help="Settings tried per model when tuning")
    p.add_argument("--no-ensemble", action="store_true", help="Skip the top-3 ensemble")
    p.add_argument("--no-threshold", action="store_true", help="Skip decision-threshold tuning")
    p.add_argument("--imbalance", choices=["auto", "smote", "class_weight", "none"], default="auto",
                   help="Class-imbalance handling (classification)")
    p.add_argument("--categorical", nargs="*", default=[], help="Force these columns to categorical")
    p.add_argument("--numeric", nargs="*", default=[], help="Force these columns to numeric")
    p.add_argument("--impute", choices=["auto", "mean", "median", "knn", "mice", "model"], default="auto",
                   help="Numeric missing-value method (auto = chosen per column)")
    p.add_argument("--cat-impute", choices=["auto", "mode", "missing_category"], default="auto",
                   help="Categorical missing-value method")
    p.add_argument("--impute-col", nargs="*", default=[], metavar="COLUMN=METHOD",
                   help="Per-column override, e.g. --impute-col age=knn income=mice city=missing_category")
    args = p.parse_args()

    if args.config:
        cfg = ExperimentConfig(**json.loads(Path(args.config).read_text()))
    else:
        if not args.target:
            p.error("--target is required unless --config is given")
        cfg = ExperimentConfig(
            target=args.target, dataset_name=Path(args.data).stem, task=args.task, random_seed=args.seed,
            cv_folds=args.cv_folds, n_repeats=args.repeats, max_rows=args.max_rows, drop_columns=args.drop,
            models=args.models, primary_metric=args.metric, use_mlflow=args.mlflow,
            tune=not args.no_tune, n_iter=args.n_iter, ensemble=not args.no_ensemble,
            tune_threshold=not args.no_threshold, imbalance=args.imbalance,
            categorical_columns=args.categorical, numeric_columns=args.numeric,
            imputation=args.impute, cat_imputation=args.cat_impute,
            imputation_overrides=dict(item.split("=", 1) for item in args.impute_col),
        )

    df = load_dataset(args.data)
    outcome = AutoResearchAgent(cfg, progress=lambda m, f: print(f"[{f:4.0%}] {m}")).run(df)

    print("\n" + outcome.summary.replace("**", ""))
    print(f"\nReport: {outcome.run_dir}/report.md")


if __name__ == "__main__":
    main()
