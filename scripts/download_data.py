"""Download the two UCI datasets named in the proposal into data/raw/.

  Bank Marketing (classification): https://archive.ics.uci.edu/dataset/222/bank+marketing
  Wine Quality (regression):       https://archive.ics.uci.edu/dataset/186/wine+quality
"""

from __future__ import annotations

import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
BANK_URL = "https://archive.ics.uci.edu/static/public/222/bank+marketing.zip"
WINE_URL = "https://archive.ics.uci.edu/static/public/186/wine+quality.zip"


def fetch(url: str) -> bytes:
    print(f"Downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "AutoResearch-AI/0.1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def download_bank() -> None:
    outer = zipfile.ZipFile(io.BytesIO(fetch(BANK_URL)))
    # The UCI archive nests bank-additional.zip inside the outer zip.
    inner_name = next(n for n in outer.namelist() if n.endswith("bank-additional.zip"))
    inner = zipfile.ZipFile(io.BytesIO(outer.read(inner_name)))
    for member in inner.namelist():
        if member.endswith(("bank-additional-full.csv", "bank-additional-names.txt")):
            (RAW / Path(member).name).write_bytes(inner.read(member))
    print("  saved bank-additional-full.csv")


def download_wine() -> None:
    z = zipfile.ZipFile(io.BytesIO(fetch(WINE_URL)))
    frames = []
    for colour in ("red", "white"):
        name = f"winequality-{colour}.csv"
        data = z.read(name)
        (RAW / name).write_bytes(data)
        frame = pd.read_csv(io.BytesIO(data), sep=";")
        frame.insert(0, "wine_type", colour)
        frames.append(frame)
    pd.concat(frames, ignore_index=True).to_csv(RAW / "winequality-combined.csv", index=False)
    print("  saved winequality-red.csv, winequality-white.csv, winequality-combined.csv")


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    try:
        download_bank()
        download_wine()
    except Exception as exc:
        sys.exit(f"Download failed: {exc}\nDownload manually from the UCI links above into {RAW}.")
