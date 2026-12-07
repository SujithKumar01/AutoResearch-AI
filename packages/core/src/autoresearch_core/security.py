"""Passwords (Argon2id), access tokens (JWT) and refresh tokens (opaque, stored hashed).

docs/SYSTEM_DESIGN.md §6. Parameters follow the RFC 9106 low-memory profile (m=64 MiB, t=3, p=4).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4, hash_len=32, salt_len=16)
# Verified against when the email is unknown, so both paths take the same time (no user enumeration).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN, PASSWORD_MAX = 12, 128
JWT_ALG = "HS256"
ACCESS_TYPE = "access"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def password_problems(password: str, email: str) -> list[str]:
    """Simple, explainable rules. No composition rules (NIST SP 800-63B): length and obvious weak choices."""
    problems = []
    if len(password) < PASSWORD_MIN:
        problems.append(f"must be at least {PASSWORD_MIN} characters")
    if len(password) > PASSWORD_MAX:
        problems.append(f"must be at most {PASSWORD_MAX} characters")
    local = email.split("@", 1)[0].lower()
    if local and len(local) >= 4 and local in password.lower():
        problems.append("must not contain your email name")
    if len(set(password)) < 4:
        problems.append("is too repetitive")
    return problems


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID
    expires_at: datetime


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID, secret: str, minutes: int) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": ACCESS_TYPE,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, secret, algorithm=JWT_ALG)


class InvalidToken(Exception):
    pass


def decode_access_token(token: str, secret: str) -> AccessClaims:
    try:
        data = jwt.decode(token, secret, algorithms=[JWT_ALG], options={"require": ["sub", "sid", "exp", "typ"]})
    except jwt.PyJWTError as exc:
        raise InvalidToken(type(exc).__name__) from exc
    if data.get("typ") != ACCESS_TYPE:
        raise InvalidToken("wrong token type")
    try:
        return AccessClaims(uuid.UUID(data["sub"]), uuid.UUID(data["sid"]), datetime.fromtimestamp(data["exp"], UTC))
    except (ValueError, TypeError) as exc:
        raise InvalidToken("malformed claims") from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


def constant_time_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def ip_fingerprint(ip: str | None, secret: str) -> bytes | None:
    """Keyed hash of the client IP: lets us correlate abuse without storing raw addresses."""
    if not ip:
        return None
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).digest()
