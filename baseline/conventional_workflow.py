"""Conventional (manually configured) workflow, used as the comparison point for RQ2.

This is written the way a data scientist would usually do it by hand for each dataset:
choose columns, encode, scale, split, train a few models, report test scores. It is kept
deliberately separate from the autoresearch package so the comparison is fair.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SEED = 42


def bank_marketing(drop_duration: bool = False) -> dict:
    df = pd.read_csv(RAW / "bank-additional-full.csv", sep=";")
    y = (df["y"] == "yes").astype(int)
    X = df.drop(columns=["y"] + (["duration"] if drop_duration else []))
    cat = X.select_dtypes("object").columns.tolist()
    num = [c for c in X.columns if c not in cat]
    pre = ColumnTransformer([("num", StandardScaler(), num), ("cat", OneHotEncoder(handle_unknown="ignore"), cat)])
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=SEED, stratify=y)
    models = {
        "Logistic Regression": LogisticRegression(max_iter=2000),
        "Decision Tree": DecisionTreeClassifier(random_state=SEED),
        "Random Forest": RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=-1),
    }
    out = {}
    for name, model in models.items():
        t = time.perf_counter()
        pipe = Pipeline([("pre", pre), ("model", model)]).fit(X_tr, y_tr)
        pred = pipe.predict(X_te)
        out[name] = {"accuracy": accuracy_score(y_te, pred), "f1": f1_score(y_te, pred), "seconds": time.perf_counter() - t}
    return out


def wine_quality() -> dict:
    red = pd.read_csv(RAW / "winequality-red.csv", sep=";").assign(is_red=1)
    white = pd.read_csv(RAW / "winequality-white.csv", sep=";").assign(is_red=0)
    df = pd.concat([red, white], ignore_index=True)
    y = df["quality"].astype(float)
    X = df.drop(columns=["quality"])
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=SEED)
    models = {
        "Linear Regression": LinearRegression(),
        "Decision Tree": DecisionTreeRegressor(random_state=SEED),
        "Random Forest": RandomForestRegressor(n_estimators=200, random_state=SEED, n_jobs=-1),
    }
    out = {}
    for name, model in models.items():
        t = time.perf_counter()
        pipe = Pipeline([("scale", StandardScaler()), ("model", model)]).fit(X_tr, y_tr)
        pred = pipe.predict(X_te)
        out[name] = {
            "mae": mean_absolute_error(y_te, pred),
            "rmse": float(np.sqrt(mean_squared_error(y_te, pred))),
            "r2": r2_score(y_te, pred),
            "seconds": time.perf_counter() - t,
        }
    return out


if __name__ == "__main__":
    if not (RAW / "bank-additional-full.csv").exists():
        sys.exit("Run `python scripts/download_data.py` first.")
    results = {"bank_marketing": bank_marketing(), "wine_quality": wine_quality()}
    out = ROOT / "reports" / "conventional_baseline.json"
    out.write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    print(f"\nSaved to {out}")
