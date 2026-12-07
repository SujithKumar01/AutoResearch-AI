import uuid
from datetime import UTC, datetime

import jwt
import pytest

from autoresearch_core.models import WorkspaceRole
from autoresearch_core.security import (
    InvalidToken,
    create_access_token,
    decode_access_token,
    hash_password,
    password_problems,
    token_hash,
    verify_password,
)
from autoresearch_core.tenancy import Action, Forbidden, TenantContext
from autoresearch_core.text import BadCursor, decode_cursor, encode_cursor, escape_cell, sanitize_filename

SECRET = "s" * 40


def test_password_hash_roundtrip_and_argon2id() -> None:
    h = hash_password("correct horse battery staple")
    assert h.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", h)
    assert not verify_password("wrong password!!", h)
    assert not verify_password("anything at all", None)  # unknown user: dummy hash, still False


@pytest.mark.parametrize(
    ("pw", "fragment"), [("short", "at least 12"), ("aaaaaaaaaaaaaa", "repetitive"), ("alice-secret-123", "email name")]
)
def test_password_rules(pw: str, fragment: str) -> None:
    assert any(fragment in p for p in password_problems(pw, "alice@example.org"))


def test_good_password_has_no_problems() -> None:
    assert password_problems("purple-tractor-wednesday", "alice@example.org") == []


def test_access_token_roundtrip() -> None:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    claims = decode_access_token(create_access_token(uid, sid, SECRET, 15), SECRET)
    assert (claims.user_id, claims.session_id) == (uid, sid)
    assert claims.expires_at > datetime.now(UTC)


def test_access_token_rejects_tampering_expiry_and_wrong_type() -> None:
    uid, sid = uuid.uuid4(), uuid.uuid4()
    with pytest.raises(InvalidToken):
        decode_access_token(create_access_token(uid, sid, SECRET, 15), "x" * 40)  # wrong key
    with pytest.raises(InvalidToken, match="Expired"):
        decode_access_token(create_access_token(uid, sid, SECRET, -1), SECRET)
    forged = jwt.encode({"sub": str(uid), "sid": str(sid), "typ": "refresh", "exp": 4102444800}, SECRET, "HS256")
    with pytest.raises(InvalidToken, match="type"):
        decode_access_token(forged, SECRET)
    none_alg = jwt.encode({"sub": str(uid), "sid": str(sid), "typ": "access", "exp": 4102444800}, None, "none")
    with pytest.raises(InvalidToken):
        decode_access_token(none_alg, SECRET)


def test_refresh_token_hash_is_stable_and_not_the_token() -> None:
    assert token_hash("abc") == token_hash("abc") != b"abc"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\data.csv", "data.csv"),
        ("re\u0000port\u202e.csv", "report.csv"),
        ("my data (final).csv", "my data (final).csv"),
        ("<script>alert(1)</script>.csv", "script_.csv"),  # "/" is a path separator
        ("", "dataset.csv"),
        ("....", "dataset.csv"),
    ],
)
def test_sanitize_filename(raw: str, expected: str) -> None:
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_keeps_extension_when_truncating() -> None:
    name = sanitize_filename("a" * 300 + ".csv")
    assert len(name) <= 120 and name.endswith(".csv")


@pytest.mark.parametrize("formula", ["=1+1", "+cmd", "-2+3", "@SUM(A1)"])
def test_escape_cell_neutralises_formulas(formula: str) -> None:
    assert escape_cell(formula).startswith("'")


def test_escape_cell_truncates_and_ignores_numbers() -> None:
    assert len(escape_cell("x" * 500)) == 200
    assert escape_cell(3.5) == 3.5


def test_cursor_roundtrip_and_garbage() -> None:
    ts, rid = datetime(2026, 11, 7, 12, 0, tzinfo=UTC), uuid.uuid4()
    assert decode_cursor(encode_cursor(ts, rid)) == (ts, rid)
    with pytest.raises(BadCursor):
        decode_cursor("not-a-cursor")


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        (WorkspaceRole.viewer, {Action.read}),
        (WorkspaceRole.member, {Action.read, Action.write}),
        (WorkspaceRole.admin, {Action.read, Action.write, Action.delete, Action.manage_members, Action.read_audit}),
        (WorkspaceRole.owner, set(Action)),
    ],
)
def test_role_matrix(role: WorkspaceRole, allowed: set[Action]) -> None:
    ctx = TenantContext(uuid.uuid4(), uuid.uuid4(), role)
    for action in Action:
        assert ctx.can(action) is (action in allowed), (role, action)
        if action not in allowed:
            with pytest.raises(Forbidden):
                ctx.require(action)
