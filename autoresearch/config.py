"""Experiment configuration. Every run saves this so it can be repeated exactly."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
EXPERIMENTS_DIR = PROJECT_ROOT / "experiments"
REPORTS_DIR = PROJECT_ROOT / "reports"


@dataclass
class ExperimentConfig:
    target: str
    dataset_name: str = "dataset"
    task: str | None = None  # "classification" / "regression"; None = auto-detect
    random_seed: int = 42
    test_size: float = 0.2
    cv_folds: int = 5
    n_repeats: int = 3  # extra train/test splits with new seeds, to measure stability
    max_rows: int | None = 50_000  # larger datasets are sampled (seeded) to keep runs manageable
    models: list[str] | None = None  # None = every model available for the task
    drop_columns: list[str] = field(default_factory=list)
    categorical_columns: list[str] = field(default_factory=list)  # force these to categorical
    numeric_columns: list[str] = field(default_factory=list)  # force these to numeric
    primary_metric: str | None = None  # None = chosen automatically
    leakage_scan: bool = True
    tune: bool = True  # bounded randomised hyperparameter search per model (training data only)
    n_iter: int = 15  # settings tried per model
    ensemble: bool = True  # add an ensemble of the 3 best models
    tune_threshold: bool = True  # binary classification: choose the decision cut-off by CV
    # Class imbalance (classification): "auto" lets CV choose per model between no balancing,
    # class weights and SMOTE; "smote" / "class_weight" force one; "none" turns it off.
    imbalance: str = "auto"
    # Missing values: "auto" picks a method per column from its missing rate, skew and links to
    # other columns (see autoresearch/imputation.py). Or force one method for every column.
    imputation: str = "auto"  # numeric: auto | mean | median | knn | mice | model
    cat_imputation: str = "auto"  # categorical: auto | mode | missing_category
    imputation_overrides: dict[str, str] = field(default_factory=dict)  # per column, e.g. {"age": "knn"}
    use_mlflow: bool = False
    output_dir: str = str(EXPERIMENTS_DIR)

    def to_dict(self) -> dict:
        return asdict(self)
