"""Small, security-relevant text helpers: filenames, slugs, cursors, spreadsheet-safe cell values."""

from __future__ import annotations

import base64
import json
import re
import secrets
import unicodedata
import uuid
from datetime import datetime
from typing import Any

_FILENAME_OK = re.compile(r"[^\w.() \-]+")  # \w: letters and digits in any script, and _
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
MAX_FILENAME = 120


def sanitize_filename(raw: str | None, default: str = "dataset.csv") -> str:
    """Display-only filename: no paths, control characters or odd Unicode. Never used as a storage key."""
    if not raw:
        return default
    name = unicodedata.normalize("NFKC", raw)
    name = name.replace("\\", "/").split("/")[-1]  # drop any directory part (../../etc/passwd -> passwd)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = _FILENAME_OK.sub("_", name).strip(" .")
    if not name or set(name) <= {"_", "."}:
        return default
    if len(name) > MAX_FILENAME:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: MAX_FILENAME - len(ext) - 1] + dot + ext) if dot and len(ext) <= 10 else name[:MAX_FILENAME]
    return name


def slugify(text: str, *, suffix: bool = True) -> str:
    base = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40] or "workspace"
    return f"{base}-{secrets.token_hex(3)}" if suffix else base


def escape_cell(value: Any, max_len: int = 200) -> Any:
    """For previews/exports: truncate long text and neutralise spreadsheet formulas (CSV injection)."""
    if not isinstance(value, str):
        return value
    text = value if len(value) <= max_len else value[: max_len - 1] + "…"
    return "'" + text if text.startswith(_FORMULA_START) else text


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    raw = json.dumps([created_at.isoformat(), str(row_id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class BadCursor(ValueError):
    pass


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        ts, rid = json.loads(raw)
        return datetime.fromisoformat(ts), uuid.UUID(rid)
    except (ValueError, TypeError) as exc:
        raise BadCursor("invalid cursor") from exc
