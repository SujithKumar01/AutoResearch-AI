"""Dataset validation, profiling, data-quality score and preview (docs/SYSTEM_DESIGN.md §2).

Reuses the prototype's tested type-repair and profiling rules (``autoresearch.profiler``, ADR-004). The original
file is only read, never modified. This module moves into ``packages/engine`` in Phase 3.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from autoresearch.profiler import detect_task, prepare_dataframe, profile_dataset, suggest_target
from autoresearch_core.text import escape_cell

PROFILER_VERSION = "profile/1.0 (prototype rules 2026-11-05)"
PREVIEW_ROWS = 50
SAMPLE_BYTES = 1 << 20
DELIMITERS = ",;\t|"


class DatasetRejected(Exception):
    """Validation failure the user can act on. ``code`` is stable; ``detail`` is shown to the user."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Limits:
    max_rows: int
    max_columns: int


@dataclass
class ProfileResult:
    encoding: str
    delimiter: str
    n_rows: int
    n_columns: int
    schema: list[dict[str, Any]]
    profile: dict[str, Any]
    quality_score: float
    quality_breakdown: list[dict[str, Any]]
    preview: dict[str, Any]
    header_fixes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------------------- reading


def detect_encoding(sample: bytes) -> str:
    if b"\x00" in sample:
        raise DatasetRejected("unsupported_file_type", "The file contains binary data; upload a CSV text file.")
    try:
        sample.decode("utf-8-sig")
        return "utf-8-sig" if sample.startswith(b"\xef\xbb\xbf") else "utf-8"
    except UnicodeDecodeError as exc:
        if exc.start >= len(sample) - 4:  # a multi-byte character cut by the sample boundary
            return "utf-8"
        return "cp1252"


def detect_delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines()[:50] if ln.strip()]
    if not lines:
        raise DatasetRejected("empty_file", "The file is empty.")
    try:
        return csv.Sniffer().sniff("\n".join(lines), delimiters=DELIMITERS).delimiter
    except csv.Error:
        counts = {d: lines[0].count(d) for d in DELIMITERS}
        best = max(counts, key=lambda d: counts[d])
        return best if counts[best] else ","


def _raw_header(text: str, delimiter: str) -> list[str]:
    return next(csv.reader(io.StringIO(text), delimiter=delimiter), [])


def read_table(path: Path, limits: Limits) -> tuple[pd.DataFrame, str, str, list[str]]:
    with path.open("rb") as fh:
        sample = fh.read(SAMPLE_BYTES)
    if not sample.strip():
        raise DatasetRejected("empty_file", "The file is empty.")
    encoding = detect_encoding(sample)
    text = sample.decode(encoding, errors="replace")
    delimiter = detect_delimiter(text)
    header = _raw_header(text, delimiter)
    if len(header) > limits.max_columns:
        raise DatasetRejected("too_many_columns", f"{len(header)} columns; the limit is {limits.max_columns}.")
    try:
        df = pd.read_csv(
            path,
            sep=delimiter,
            encoding=encoding,
            nrows=limits.max_rows + 1,
            low_memory=False,
            on_bad_lines="error",
            encoding_errors="replace",
        )
    except pd.errors.ParserError as exc:
        raise DatasetRejected("csv_parse_error", f"The file could not be read as CSV: {str(exc)[:200]}") from exc
    except pd.errors.EmptyDataError as exc:
        raise DatasetRejected("empty_file", "The file has no columns.") from exc
    if len(df) > limits.max_rows:
        raise DatasetRejected("too_many_rows", f"More than {limits.max_rows:,} rows; the limit is {limits.max_rows:,}.")
    if len(df) == 0:
        raise DatasetRejected("no_rows", "The file has a header but no data rows.")
    if df.shape[1] < 2:
        raise DatasetRejected("too_few_columns", "At least two columns are needed (features and a target).")
    df, fixes = _fix_header(df, header)
    return df, encoding, delimiter, fixes


def _fix_header(df: pd.DataFrame, raw: list[str]) -> tuple[pd.DataFrame, list[str]]:
    """Empty and duplicate column names get stable, explained replacements."""
    fixes, names, seen = [], [], set()
    raw = (raw + [""] * len(df.columns))[: len(df.columns)]
    for i, original in enumerate(raw):
        name = original.strip()
        if not name:
            name = f"column_{i + 1}"
            fixes.append(f"column {i + 1} had no name; named '{name}'")
        if name in seen:
            n = 2
            while f"{name}_{n}" in seen:
                n += 1
            fixes.append(f"duplicate column name '{name}' renamed to '{name}_{n}'")
            name = f"{name}_{n}"
        seen.add(name)
        names.append(name)
    df.columns = names
    return df, fixes


# ------------------------------------------------------------------------------------------- quality


def _rule(rule: str, deduction: float, cap: float, evidence: dict[str, Any], explanation: str) -> dict[str, Any]:
    return {
        "rule": rule,
        "deduction": round(min(deduction, cap), 2),
        "cap": cap,
        "evidence": evidence,
        "explanation": explanation,
    }


def quality_score(df: pd.DataFrame, profile: dict[str, Any]) -> tuple[float, list[dict[str, Any]]]:
    """Transparent score: 100 minus capped penalties, each with its evidence (docs/SYSTEM_DESIGN.md §2.3)."""
    cols = profile["columns"]
    n_rows = profile["n_rows"]
    by_kind = lambda kind: [c["column"] for c in cols if c["kind"] == kind]  # noqa: E731
    heavy_missing = [c["column"] for c in cols if c["missing_pct"] > 50]
    repaired = sorted({c["column"] for c in profile.get("conversions", [])})
    high_card = [c["column"] for c in cols if c["kind"] in ("high_cardinality",) and c["n_unique"] > 0.5 * n_rows]
    dup_pct = 100 * profile["duplicate_rows"] / max(n_rows, 1)
    usable = [c for c in cols if c["kind"] not in ("id", "constant", "text")]
    rows_per_feature = n_rows / max(len(usable) - 1, 1)

    outliers = []
    for c in cols:
        if c["kind"] == "numeric" and c["column"] in df:
            v = pd.to_numeric(df[c["column"]], errors="coerce").dropna()
            if len(v) >= 20:
                q1, q3 = np.percentile(v, [25, 75])
                iqr = q3 - q1
                share = float(((v < q1 - 3 * iqr) | (v > q3 + 3 * iqr)).mean()) if iqr > 0 else 0.0
                if share > 0.05:
                    outliers.append({"column": c["column"], "extreme_share_pct": round(100 * share, 1)})

    rules = [
        _rule(
            "missing_cells",
            0.5 * profile["missing_pct"],
            20,
            {"missing_pct": profile["missing_pct"]},
            "Share of empty cells across the whole table.",
        ),
        _rule(
            "mostly_missing_columns",
            3 * len(heavy_missing),
            15,
            {"columns": heavy_missing},
            "Columns that are more than half empty carry little information.",
        ),
        _rule(
            "duplicate_rows",
            dup_pct,
            10,
            {"duplicate_rows": profile["duplicate_rows"], "duplicate_pct": round(dup_pct, 2)},
            "Exact duplicate rows can leak between training and test data.",
        ),
        _rule(
            "constant_columns",
            2 * len(by_kind("constant")),
            10,
            {"columns": by_kind("constant")},
            "Columns with a single value cannot help a model.",
        ),
        _rule(
            "id_like_columns",
            1 * len(by_kind("id")),
            5,
            {"columns": by_kind("id")},
            "Identifier columns are excluded from modelling; they can leak row order or identity.",
        ),
        _rule(
            "high_cardinality",
            2 * len(high_card),
            10,
            {"columns": high_card},
            "Categorical columns where most values are unique are hard to learn from.",
        ),
        _rule(
            "type_repairs",
            1 * len(repaired),
            5,
            {"columns": repaired},
            "Columns stored with the wrong type (e.g. numbers as text) were repaired in a working copy.",
        ),
        _rule(
            "rows_per_feature",
            10 if rows_per_feature < 10 else 0,
            10,
            {
                "rows": n_rows,
                "usable_features": max(len(usable) - 1, 0),
                "rows_per_feature": round(rows_per_feature, 1),
            },
            "Fewer than 10 rows per feature makes models unstable.",
        ),
        _rule(
            "extreme_outliers",
            1 * len(outliers),
            5,
            {"columns": outliers},
            "Numeric columns where over 5% of values are extreme (beyond 3 x IQR).",
        ),
    ]
    rules.append(
        {
            "rule": "class_imbalance",
            "deduction": 0.0,
            "cap": 10,
            "evidence": {"applies": "when a target is chosen (experiment planning)"},
            "explanation": "Severe imbalance (< 5% minority) is scored once the target is known.",
        }
    )
    score = max(0.0, 100.0 - sum(r["deduction"] for r in rules))
    return round(score, 2), rules


def quality_band(score: float) -> str:
    return "good" if score >= 85 else "fair" if score >= 70 else "needs attention"


# ------------------------------------------------------------------------------------------- profile


def _json_safe(v: Any) -> Any:
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    if isinstance(v, np.generic):
        return _json_safe(v.item())
    if isinstance(v, pd.Timestamp):
        return v.isoformat()
    return v


def build_preview(df: pd.DataFrame) -> dict[str, Any]:
    head = df.head(PREVIEW_ROWS)
    rows = [[escape_cell(_json_safe(v)) for v in row] for row in head.itertuples(index=False, name=None)]
    return {"columns": [str(c) for c in df.columns], "rows": rows, "total_rows": len(df)}


def warnings_from(profile: dict[str, Any], breakdown: list[dict[str, Any]], header_fixes: list[str]) -> list[str]:
    out = list(header_fixes)
    for r in breakdown:
        ev = r["evidence"]
        if r["deduction"] <= 0:
            continue
        if r["rule"] == "duplicate_rows":
            out.append(f"{ev['duplicate_rows']} exact duplicate rows ({ev['duplicate_pct']}%).")
        elif r["rule"] == "rows_per_feature":
            out.append(f"Only {ev['rows_per_feature']} rows per usable feature; results may be unstable.")
        elif ev.get("columns"):
            names = [c if isinstance(c, str) else c["column"] for c in ev["columns"]]
            out.append(f"{r['explanation']} Columns: {', '.join(names[:8])}{' …' if len(names) > 8 else ''}.")
    for c in profile["columns"]:
        if "Mark as categorical" in c["reason"]:
            out.append(f"'{c['column']}' has few whole-number levels: check whether it is a count or a code.")
    return out


def profile_file(path: Path, limits: Limits) -> ProfileResult:
    raw, encoding, delimiter, header_fixes = read_table(path, limits)
    repaired, conversions = prepare_dataframe(raw, target=None)
    profile = profile_dataset(repaired, conversions)
    score, breakdown = quality_score(repaired, profile)

    candidates = []
    suggested = suggest_target(repaired)
    for col in dict.fromkeys([suggested, str(repaired.columns[-1])]):
        y = repaired[col].dropna()
        if y.nunique() >= 2:
            det = detect_task(y)
            candidates.append(
                {
                    "column": col,
                    "task": det.task,
                    "confidence": det.confidence,
                    "reason": det.reason,
                    "n_classes": det.n_classes,
                }
            )
    profile.update(
        target_candidates=candidates,
        quality_band=quality_band(score),
        warnings=warnings_from(profile, breakdown, header_fixes),
        header_fixes=header_fixes,
        original_columns=[str(c) for c in raw.columns],
    )
    schema = [
        {"name": c["column"], "kind": c["kind"], "dtype": c["dtype"], "nullable": c["missing"] > 0}
        for c in profile["columns"]
    ]
    return ProfileResult(
        encoding=encoding,
        delimiter=delimiter,
        n_rows=int(raw.shape[0]),
        n_columns=int(raw.shape[1]),
        schema=schema,
        profile=_deep_json_safe(profile),
        quality_score=score,
        quality_breakdown=_deep_json_safe(breakdown),
        preview=build_preview(raw),
        header_fixes=header_fixes,
    )


def _deep_json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _deep_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_deep_json_safe(v) for v in obj]
    return _json_safe(obj)
