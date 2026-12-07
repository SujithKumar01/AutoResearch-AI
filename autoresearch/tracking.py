"""Experiment tracking: each run gets its own folder with config, results, checks and environment."""

from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGES = ["pandas", "numpy", "scikit-learn", "xgboost", "streamlit", "mlflow"]


def _json_default(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return str(obj)


def environment_info() -> dict:
    versions = {}
    for pkg in PACKAGES:
        try:
            versions[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            pass
    return {"python": sys.version.split()[0], "platform": platform.platform(), "packages": versions}


def dataset_fingerprint(df: pd.DataFrame) -> str:
    """SHA-256 of the dataset contents, so a report can be tied to the exact data used."""
    digest = hashlib.sha256(pd.util.hash_pandas_object(df, index=True).values.tobytes())
    digest.update(",".join(map(str, df.columns)).encode())
    return digest.hexdigest()


class ExperimentTracker:
    def __init__(self, base_dir: str | Path, dataset_name: str):
        slug = re.sub(r"[^A-Za-z0-9]+", "-", dataset_name).strip("-").lower() or "dataset"
        self.run_id = f"{datetime.now():%Y%m%d-%H%M%S}_{slug}"
        self.dir = Path(base_dir) / self.run_id
        self.dir.mkdir(parents=True, exist_ok=True)

    def log_json(self, name: str, obj) -> Path:
        path = self.dir / f"{name}.json"
        path.write_text(json.dumps(obj, indent=2, default=_json_default))
        return path

    def log_text(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text)
        return path


def log_to_mlflow(run_id: str, config: dict, results: list[dict], primary: str) -> bool:
    """Optional MLflow logging. Returns False if MLflow is not installed."""
    try:
        import mlflow
    except ImportError:
        return False
    mlflow.set_experiment("AutoResearch-AI")
    with mlflow.start_run(run_name=run_id):
        mlflow.log_params({k: str(v)[:250] for k, v in config.items()})
        for r in results:
            with mlflow.start_run(run_name=r["name"], nested=True):
                mlflow.log_metric(f"cv_{primary}", r["cv_mean"])
                for k, v in r["test_metrics"].items():
                    mlflow.log_metric(f"test_{k}", v)
    return True
