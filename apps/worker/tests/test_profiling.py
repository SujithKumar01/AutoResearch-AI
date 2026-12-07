from pathlib import Path

import pytest

from autoresearch_worker.profiling import DatasetRejected, Limits, profile_file, read_table

LIMITS = Limits(max_rows=1000, max_columns=20)


def write(tmp_path: Path, content: bytes | str, name: str = "d.csv") -> Path:
    p = tmp_path / name
    p.write_bytes(content.encode() if isinstance(content, str) else content)
    return p


def churn_like(n: int = 120) -> str:
    rows = ["customerID,SeniorCitizen,tenure,TotalCharges,Contract,Churn"]
    for i in range(n):
        total = " " if i % 40 == 0 else f"{(i % 70) * 20.5:.2f}"
        rows.append(f"C{i:05d},{i % 2},{i % 70},{total},{['Month', 'Year'][i % 2]},{['No', 'Yes'][i % 3 == 0]}")
    return "\n".join(rows) + "\n"


def test_profile_repairs_types_and_scores_quality(tmp_path: Path) -> None:
    r = profile_file(write(tmp_path, churn_like()), LIMITS)
    cols = {c["column"]: c for c in r.profile["columns"]}
    assert cols["customerID"]["kind"] == "id"
    assert cols["SeniorCitizen"]["kind"] == "categorical"  # 0/1 flag, not a number
    assert cols["TotalCharges"]["kind"] == "numeric"  # numbers stored as text, repaired
    assert any(c["column"] == "TotalCharges" for c in r.profile["conversions"])
    assert r.n_rows == 120 and r.n_columns == 6 and r.delimiter == ","
    assert 0 < r.quality_score <= 100
    rules = {b["rule"]: b for b in r.quality_breakdown}
    assert rules["id_like_columns"]["deduction"] == 1 and rules["id_like_columns"]["evidence"]["columns"] == [
        "customerID"
    ]
    assert r.quality_score == pytest.approx(100 - sum(b["deduction"] for b in r.quality_breakdown))
    assert r.profile["target_candidates"][0]["column"] == "Churn"
    assert r.preview["columns"][0] == "customerID" and len(r.preview["rows"]) == 50


def test_semicolon_latin1_and_header_fixes(tmp_path: Path) -> None:
    body = "a;;a;caf\xe9\n" + "\n".join(f"{i};{i * 2};{i % 3};x{i % 4}" for i in range(30)) + "\n"
    r = profile_file(write(tmp_path, body.encode("cp1252")), LIMITS)
    assert r.delimiter == ";" and r.encoding == "cp1252"
    assert [s["name"] for s in r.schema] == ["a", "column_2", "a_2", "café"]
    assert len(r.header_fixes) == 2


def test_preview_neutralises_formulas(tmp_path: Path) -> None:
    body = "x,y\n" + "\n".join(f'=HYPERLINK("http://evil"),{i}' for i in range(30))
    r = profile_file(write(tmp_path, body), LIMITS)
    assert r.preview["rows"][0][0].startswith("'=")


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ("", "empty_file"),
        ("only_header,b\n", "no_rows"),
        ("single\n1\n2\n", "too_few_columns"),
        (b"a,b\n1,\x00\n", "unsupported_file_type"),
        ("a,b\n1,2\n3,4,5,6\n", "csv_parse_error"),
    ],
)
def test_rejections(tmp_path: Path, content: str | bytes, code: str) -> None:
    with pytest.raises(DatasetRejected) as err:
        read_table(write(tmp_path, content), LIMITS)
    assert err.value.code == code


def test_row_and_column_limits(tmp_path: Path) -> None:
    with pytest.raises(DatasetRejected, match="limit") as err:
        read_table(write(tmp_path, "a,b\n" + "1,2\n" * 1001), LIMITS)
    assert err.value.code == "too_many_rows"
    wide = ",".join(f"c{i}" for i in range(25)) + "\n" + ",".join("1" * 25) + "\n"
    with pytest.raises(DatasetRejected) as err:
        read_table(write(tmp_path, wide), LIMITS)
    assert err.value.code == "too_many_columns"
