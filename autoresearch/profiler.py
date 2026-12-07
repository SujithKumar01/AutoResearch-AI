"""Dataset analysis: type cleaning, column kinds, data quality, target suggestion, task detection.

Type detection runs in two passes:
1. `prepare_dataframe` repairs storage problems common in real files: numbers stored as text
   ("1,234", "$5", " 29.85", blanks), missing-value markers ("?", "N/A", "-"), and dates stored
   as text (expanded into year / month / day / weekday features).
2. `infer_column_kind` decides how each column is modelled and records *why*. Numeric columns
   with only two values (0/1 flags such as SeniorCitizen) are categorical, not continuous.
Users can override any decision (`categorical_columns` / `numeric_columns` in the config).
"""

from __future__ import annotations

import re
import warnings
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

TARGET_NAME_HINTS = ("target", "label", "class", "y", "outcome", "churn", "quality", "default", "price")
ID_NAME_PATTERN = re.compile(r"(^id$|_id$|^id_|id$|uuid|identifier|^index$|^unnamed)", re.IGNORECASE)
MISSING_TOKENS = {"", "?", "na", "n/a", "nan", "null", "none", "-", "--", "missing", "#n/a"}
NUMBER_JUNK = re.compile(r"[,\s$€£₹%]")
DATE_HINT = re.compile(r"\d{1,4}[-/.:]\d{1,2}")
CONVERT_SHARE = 0.95  # share of values that must parse before a text column is converted
LOW_LEVEL_INTEGERS = 10


def _is_text(s: pd.Series) -> bool:
    return pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)


def _parse_numbers(s: pd.Series) -> pd.Series:
    cleaned = s.astype(str).str.replace(NUMBER_JUNK, "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


def _parse_dates(s: pd.Series) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.to_datetime(s, errors="coerce", format="mixed")


def prepare_dataframe(df: pd.DataFrame, target: str | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Repair column storage types. Returns (clean copy, list of {column, change})."""
    df = df.copy()
    changes: list[dict] = []
    for col in list(df.columns):
        s = df[col]
        if _is_text(s):
            stripped = s.astype("object").where(s.isna(), s.astype(str).str.strip())
            is_marker = stripped.astype(str).str.lower().isin(MISSING_TOKENS) & stripped.notna()
            n_markers = int(is_marker.sum())
            s = stripped.mask(is_marker)
            marker_note = f"{n_markers} blank/placeholder values ('?', 'N/A', ' ' …) set to missing" if n_markers else ""
            nonnull = s.dropna()
            if nonnull.empty:
                df[col] = s
                continue
            numbers = _parse_numbers(nonnull)
            if numbers.notna().mean() >= CONVERT_SHARE:
                bad = int(numbers.isna().sum())
                df[col] = _parse_numbers(s).where(s.notna())
                notes = ["numbers stored as text, converted to numeric", marker_note,
                         f"{bad} unparsable values set to missing" if bad else ""]
                changes.append({"column": col, "change": "; ".join(n for n in notes if n)})
                continue
            sample = nonnull.astype(str).head(500)
            if col != target and sample.str.contains(DATE_HINT).mean() >= CONVERT_SHARE:
                dates = _parse_dates(s)
                if dates[s.notna()].notna().mean() >= CONVERT_SHARE:
                    df = _expand_dates(df, col, dates)
                    changes.append({"column": col, "change": "dates stored as text, expanded to year/month/day/weekday features"})
                    continue
            df[col] = s
            if marker_note:
                changes.append({"column": col, "change": marker_note})
        elif pd.api.types.is_datetime64_any_dtype(s) and col != target:
            df = _expand_dates(df, col, s)
            changes.append({"column": col, "change": "date column expanded to year/month/day/weekday features"})
    return df, changes


def _expand_dates(df: pd.DataFrame, col: str, dates: pd.Series) -> pd.DataFrame:
    pos = df.columns.get_loc(col)
    parts = {
        f"{col}_year": dates.dt.year, f"{col}_month": dates.dt.month,
        f"{col}_day": dates.dt.day, f"{col}_weekday": dates.dt.day_of_week,
    }
    if (dates.dt.hour.fillna(0) != 0).any():
        parts[f"{col}_hour"] = dates.dt.hour
    df = df.drop(columns=[col])
    for i, (name, values) in enumerate(parts.items()):
        df.insert(pos + i, name, values.astype("float64"))
    return df


def _is_id_like(s: pd.Series, n_rows: int) -> bool:
    n_unique = s.nunique(dropna=True)
    if ID_NAME_PATTERN.search(str(s.name)) and n_unique > 0.9 * n_rows:
        return True
    if n_rows < 50 or n_unique < n_rows:
        return False
    # Every value unique: an ID if it is text, or an increasing integer counter.
    if pd.api.types.is_integer_dtype(s):
        return bool(s.is_monotonic_increasing)
    return _is_text(s)


def infer_column_kind(s: pd.Series, n_rows: int) -> tuple[str, str]:
    """Return (kind, reason). kind: numeric | categorical | high_cardinality | text | id | constant."""
    n_unique = s.nunique(dropna=True)
    if n_unique <= 1:
        return "constant", "only one distinct value"
    if pd.api.types.is_bool_dtype(s):
        return "categorical", "true/false values"
    if _is_id_like(s, n_rows):
        return "id", "unique per row (identifier)"
    if pd.api.types.is_numeric_dtype(s):
        values = s.dropna().to_numpy(dtype=float)
        whole = bool(np.all(np.mod(values, 1) == 0))
        if n_unique == 2:
            levels = "/".join(str(int(v)) if whole else str(v) for v in sorted(np.unique(values)))
            return "categorical", f"numeric with only 2 values ({levels}): a yes/no flag"
        if whole and n_unique <= LOW_LEVEL_INTEGERS:
            return "numeric", (f"{n_unique} whole-number levels: kept numeric (ordered count/score). "
                               "Mark as categorical if they are codes")
        return "numeric", "continuous numbers" if not whole else f"whole numbers, {n_unique} distinct values"
    avg_len = s.dropna().astype(str).str.len().mean()
    if n_unique > 0.5 * n_rows and avg_len > 20:
        return "text", "long free text (not used)"
    if n_unique > 100:
        return "high_cardinality", f"{n_unique} categories: rare ones grouped"
    return "categorical", f"text labels, {n_unique} categories"


def profile_dataset(df: pd.DataFrame, conversions: list[dict] | None = None) -> dict:
    n_rows, n_cols = df.shape
    columns = []
    for name in df.columns:
        s = df[name]
        sample = s.dropna()
        kind, reason = infer_column_kind(s, n_rows)
        columns.append(
            {
                "column": str(name),
                "dtype": str(s.dtype),
                "kind": kind,
                "reason": reason,
                "missing": int(s.isna().sum()),
                "missing_pct": round(100 * float(s.isna().mean()), 2),
                "n_unique": int(s.nunique(dropna=True)),
                "example": str(sample.iloc[0]) if len(sample) else "",
            }
        )
    missing_total = int(df.isna().sum().sum())
    return {
        "n_rows": int(n_rows),
        "n_columns": int(n_cols),
        "duplicate_rows": int(df.duplicated().sum()),
        "missing_cells": missing_total,
        "missing_pct": round(100 * missing_total / max(n_rows * n_cols, 1), 2),
        "memory_mb": round(df.memory_usage(deep=True).sum() / 1e6, 2),
        "conversions": conversions or [],
        "columns": columns,
    }


def suggest_target(df: pd.DataFrame) -> str:
    lower = {str(c).lower(): c for c in df.columns}
    for hint in TARGET_NAME_HINTS:
        if hint in lower:
            return str(lower[hint])
    return str(df.columns[-1])


@dataclass
class TaskDetection:
    task: str  # classification | regression
    confidence: str  # high | medium
    reason: str
    n_classes: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def detect_task(y: pd.Series) -> TaskDetection:
    y = y.dropna()
    if _is_text(y):
        parsed = _parse_numbers(y)
        if parsed.notna().mean() >= CONVERT_SHARE:
            y = parsed.dropna()
    n_unique = int(y.nunique())
    if not pd.api.types.is_numeric_dtype(y) or pd.api.types.is_bool_dtype(y):
        return TaskDetection("classification", "high", f"Target is categorical with {n_unique} classes.", n_unique)
    if n_unique == 2:
        return TaskDetection("classification", "high", "Numeric target with exactly two values (binary).", 2)
    is_integer = bool(np.allclose(y.to_numpy(dtype=float), np.round(y.to_numpy(dtype=float))))
    if is_integer and n_unique <= 10:
        return TaskDetection(
            "regression",
            "medium",
            f"Integer target with {n_unique} ordered levels; treated as regression. "
            "Override to classification if the levels are unordered categories.",
        )
    return TaskDetection("regression", "high", f"Continuous numeric target ({n_unique} distinct values).")
