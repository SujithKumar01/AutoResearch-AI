"""Registration, login, refresh-token rotation (with reuse detection), logout, password change."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from autoresearch_api.errors import ApiError
from autoresearch_core.audit import audit
from autoresearch_core.models import AuditOutcome, AuthSession, User, Workspace, WorkspaceMember, WorkspaceRole
from autoresearch_core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    new_refresh_token,
    password_problems,
    token_hash,
    verify_password,
)
from autoresearch_core.settings import Settings
from autoresearch_core.text import slugify

INVALID_LOGIN = "Email or password is incorrect."


@dataclass(frozen=True)
class IssuedTokens:
    access: str
    refresh: str
    user: User


@dataclass(frozen=True)
class ClientInfo:
    ip_hash: bytes | None
    user_agent: str | None


def _check_password(password: str, email: str) -> None:
    problems = password_problems(password, email)
    if problems:
        raise ApiError(422, "weak_password", "Password " + "; ".join(problems) + ".")


async def _issue(
    db: AsyncSession, user: User, s: Settings, client: ClientInfo, family: uuid.UUID | None = None
) -> tuple[IssuedTokens, AuthSession]:
    refresh = new_refresh_token()
    row = AuthSession(
        user_id=user.id,
        family_id=family or uuid.uuid4(),
        token_hash=token_hash(refresh),
        expires_at=datetime.now(UTC) + timedelta(days=s.refresh_token_days),
        user_agent=(client.user_agent or "")[:300] or None,
        ip_hash=client.ip_hash,
    )
    db.add(row)
    await db.flush()
    access = create_access_token(user.id, row.id, s.secret_key.get_secret_value(), s.access_token_minutes)
    return IssuedTokens(access=access, refresh=refresh, user=user), row


async def register(
    db: AsyncSession, s: Settings, *, email: str, password: str, display_name: str, client: ClientInfo
) -> IssuedTokens:
    email = email.lower()
    _check_password(password, email)
    pw_hash = await asyncio.to_thread(hash_password, password)  # ~250 ms: keep the event loop free
    user = User(email=email, password_hash=pw_hash, display_name=display_name)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        # Same message whether or not the email exists would be ideal, but registration must say *something*;
        # rate limiting bounds enumeration (docs/SYSTEM_DESIGN.md §6).
        raise ApiError(409, "email_taken", "An account with this email already exists. Sign in instead.") from exc
    ws = Workspace(name=f"{display_name}'s workspace", slug=slugify(display_name), created_by=user.id)
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=WorkspaceRole.owner))
    tokens, _ = await _issue(db, user, s, client)
    audit(
        db,
        "auth.register",
        actor=user.id,
        workspace_id=ws.id,
        resource_type="user",
        resource_id=user.id,
        ip_hash=client.ip_hash,
        user_agent=client.user_agent,
    )
    await db.commit()
    return tokens


async def login(db: AsyncSession, s: Settings, *, email: str, password: str, client: ClientInfo) -> IssuedTokens:
    email = email.lower()
    user = await db.scalar(select(User).where(User.email == email))
    now = datetime.now(UTC)
    if user is not None and user.locked_until is not None and user.locked_until > now:
        audit(db, "auth.login", actor=user.id, outcome=AuditOutcome.denied, reason="locked", ip_hash=client.ip_hash)
        await db.commit()
        wait = int((user.locked_until - now).total_seconds()) + 1
        raise ApiError(
            429,
            "account_locked",
            f"Too many failed sign-ins. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )

    ok = await asyncio.to_thread(verify_password, password, user.password_hash if user else None)
    if user is None or not ok or not user.is_active:
        if user is not None:
            user.failed_login_count += 1
            if user.failed_login_count >= s.login_lockout_threshold:
                # Exponential backoff: 1, 2, 4 … minutes, at most an hour.
                extra = user.failed_login_count - s.login_lockout_threshold
                user.locked_until = now + timedelta(minutes=min(60, 2**extra))
            audit(
                db,
                "auth.login",
                actor=user.id,
                outcome=AuditOutcome.denied,
                reason="bad_credentials",
                ip_hash=client.ip_hash,
            )
            await db.commit()
        raise ApiError(401, "invalid_credentials", INVALID_LOGIN)

    user.failed_login_count, user.locked_until, user.last_login_at = 0, None, now
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = await asyncio.to_thread(hash_password, password)
    tokens, _ = await _issue(db, user, s, client)
    audit(db, "auth.login", actor=user.id, ip_hash=client.ip_hash, user_agent=client.user_agent)
    await db.commit()
    return tokens


async def refresh(db: AsyncSession, s: Settings, *, refresh_token: str | None, client: ClientInfo) -> IssuedTokens:
    if not refresh_token:
        raise ApiError(401, "not_authenticated", "Sign in to continue.")
    row = await db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_hash(refresh_token)).with_for_update()
    )
    now = datetime.now(UTC)
    if row is None:
        raise ApiError(401, "not_authenticated", "Your session is no longer valid. Sign in again.")
    if row.revoked_at is not None:
        # An already-rotated token was presented again: it may have been stolen. Revoke the whole family.
        await db.execute(
            update(AuthSession)
            .where(AuthSession.family_id == row.family_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        audit(
            db,
            "auth.refresh_reuse_detected",
            actor=row.user_id,
            outcome=AuditOutcome.denied,
            resource_type="session_family",
            resource_id=row.family_id,
            ip_hash=client.ip_hash,
        )
        await db.commit()
        raise ApiError(401, "session_revoked", "This session was revoked for your safety. Sign in again.")
    user = await db.get(User, row.user_id)
    if row.expires_at <= now or user is None or not user.is_active:
        raise ApiError(401, "not_authenticated", "Your session has expired. Sign in again.")
    tokens, new_row = await _issue(db, user, s, client, family=row.family_id)
    row.revoked_at, row.replaced_by = now, new_row.id
    await db.commit()
    return tokens


async def logout(db: AsyncSession, *, session_id: uuid.UUID, user_id: uuid.UUID) -> None:
    row = await db.get(AuthSession, session_id)
    if row is not None and row.user_id == user_id:
        await db.execute(
            update(AuthSession)
            .where(AuthSession.family_id == row.family_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
    audit(db, "auth.logout", actor=user_id)
    await db.commit()


async def change_password(db: AsyncSession, *, user: User, current_session: uuid.UUID, current: str, new: str) -> None:
    if not await asyncio.to_thread(verify_password, current, user.password_hash):
        raise ApiError(401, "invalid_credentials", "Current password is incorrect.")
    _check_password(new, user.email)
    user.password_hash = await asyncio.to_thread(hash_password, new)
    keep = await db.get(AuthSession, current_session)
    # Sign out everywhere else.
    await db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.family_id != (keep.family_id if keep else None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    audit(db, "auth.password_changed", actor=user.id, resource_type="user", resource_id=user.id)
    await db.commit()
