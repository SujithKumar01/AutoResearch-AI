"""Request dependencies: database session, authenticated user, CSRF protection, rate limits, tenant context."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autoresearch_api.errors import ApiError
from autoresearch_core.logging import bind_context
from autoresearch_core.models import AuthSession, User, WorkspaceMember
from autoresearch_core.security import InvalidToken, constant_time_equal, decode_access_token
from autoresearch_core.settings import Settings
from autoresearch_core.tenancy import NotFound, TenantContext

ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE = "ar_access", "ar_refresh", "ar_csrf"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.resources.sessionmaker() as session:
        yield session


DB = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# --------------------------------------------------------------------------------------------- CSRF


async def csrf_protect(request: Request) -> None:
    """Double-submit check on every state-changing request: header must equal the ``ar_csrf`` cookie."""
    if request.method not in UNSAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not constant_time_equal(cookie, header):
        raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token. Call GET /api/v1/auth/csrf first.")


# --------------------------------------------------------------------------------------------- auth


@dataclass(frozen=True)
class CurrentUser:
    user: User
    session_id: uuid.UUID

    @property
    def id(self) -> uuid.UUID:
        return self.user.id


async def current_user(request: Request, db: DB, settings: SettingsDep) -> CurrentUser:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise ApiError(401, "not_authenticated", "Sign in to continue.")
    try:
        claims = decode_access_token(token, settings.secret_key.get_secret_value())
    except InvalidToken as exc:
        code = "token_expired" if "Expired" in str(exc) else "not_authenticated"
        raise ApiError(401, code, "Your session has expired. Refresh or sign in again.") from exc
    # The session row is checked on every request, so logout and token-reuse revocation take effect at once.
    row = await db.scalar(
        select(AuthSession).where(AuthSession.id == claims.session_id, AuthSession.user_id == claims.user_id)
    )
    user = await db.get(User, claims.user_id)
    if (
        row is None
        or row.revoked_at is not None
        or row.expires_at <= datetime.now(UTC)
        or not user
        or not user.is_active
    ):
        raise ApiError(401, "not_authenticated", "Your session is no longer valid. Sign in again.")
    bind_context(user_id=str(user.id))
    return CurrentUser(user=user, session_id=row.id)


Authed = Annotated[CurrentUser, Depends(current_user)]


# --------------------------------------------------------------------------------------------- tenancy


async def tenant_context(db: AsyncSession, user_id: uuid.UUID, workspace_id: uuid.UUID) -> TenantContext:
    """Membership lookup. Not a member (or no such workspace) -> NotFound, indistinguishably."""
    member = await db.scalar(
        select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id)
    )
    if member is None:
        raise NotFound()
    bind_context(workspace_id=str(workspace_id))
    return TenantContext(user_id=user_id, workspace_id=workspace_id, role=member.role)


# --------------------------------------------------------------------------------------------- rate limits


async def rate_limit(request: Request, scope: str, identity: str, limit: int, window_s: int) -> None:
    """Fixed-window counter in Redis. Fails open if Redis is down (availability over strictness), and logs it."""
    redis = request.app.state.resources.redis
    window = int(time.time() // window_s)
    key = f"rl:{scope}:{identity}:{window}"
    try:
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_s)
    except Exception:  # noqa: BLE001
        from autoresearch_core.logging import get_logger

        get_logger(__name__).warning("rate_limit_unavailable", scope=scope)
        return
    if count > limit:
        retry = window_s - int(time.time()) % window_s
        raise ApiError(
            429,
            "rate_limited",
            f"Too many requests. Try again in {retry} seconds.",
            headers={"Retry-After": str(retry)},
        )
