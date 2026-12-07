"""Load tabular files (CSV with any common separator, Excel, Parquet)."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd


def _read_csv_sniffed(source) -> pd.DataFrame:
    # sep=None lets pandas detect ',', ';', '\t', etc. (UCI Bank and Wine use ';')
    return pd.read_csv(source, sep=None, engine="python")


def load_dataset(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".txt", ".tsv"}:
        return _read_csv_sniffed(path)
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    raise ValueError(f"Unsupported file type: {suffix}")


def load_uploaded(name: str, data: bytes) -> pd.DataFrame:
    """Load a file uploaded through Streamlit (name + raw bytes)."""
    suffix = Path(name).suffix.lower()
    buffer = io.BytesIO(data)
    if suffix in {".csv", ".txt", ".tsv"}:
        return _read_csv_sniffed(io.StringIO(data.decode("utf-8", errors="replace")))
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(buffer)
    if suffix == ".parquet":
        return pd.read_parquet(buffer)
    raise ValueError(f"Unsupported file type: {suffix}")
