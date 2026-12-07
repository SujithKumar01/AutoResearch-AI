"""/api/v1/auth and /api/v1/users/me."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from autoresearch_api.deps import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    DB,
    REFRESH_COOKIE,
    Authed,
    SettingsDep,
    client_ip,
    rate_limit,
)
from autoresearch_api.schemas import ChangePasswordIn, LoginIn, MeOut, RegisterIn, UpdateMeIn, UserOut, WorkspaceSummary
from autoresearch_api.services import auth as svc
from autoresearch_core.models import Workspace, WorkspaceMember
from autoresearch_core.security import ip_fingerprint, new_csrf_token
from autoresearch_core.settings import Settings

router = APIRouter(tags=["auth"])
REFRESH_PATH = "/api/v1/auth"


def _client(request: Request, s: Settings) -> svc.ClientInfo:
    return svc.ClientInfo(
        ip_hash=ip_fingerprint(client_ip(request), s.secret_key.get_secret_value()),
        user_agent=request.headers.get("user-agent"),
    )


def _set_session_cookies(response: Response, tokens: svc.IssuedTokens, s: Settings) -> None:
    secure = s.secure_cookies
    response.set_cookie(
        ACCESS_COOKIE,
        tokens.access,
        max_age=s.access_token_minutes * 60,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=secure,
        samesite="lax",
        path=REFRESH_PATH,
    )
    _set_csrf(response, s)


def _set_csrf(response: Response, s: Settings) -> str:
    token = new_csrf_token()
    # Readable by the web app's JavaScript (that is the point of double-submit); useless to other sites.
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=False,
        secure=s.secure_cookies,
        samesite="lax",
        path="/",
    )
    return token


def _clear(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)


async def _me(db: DB, user_id: object, user: object) -> MeOut:
    rows = (
        await db.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id, Workspace.deleted_at.is_(None))
            .order_by(Workspace.created_at)
        )
    ).all()
    return MeOut(
        user=UserOut.model_validate(user),
        workspaces=[WorkspaceSummary(id=w.id, name=w.name, slug=w.slug, role=r) for w, r in rows],
    )


@router.get("/auth/csrf", status_code=status.HTTP_204_NO_CONTENT, summary="Issue a CSRF token cookie")
async def csrf(response: Response, s: SettingsDep) -> None:
    _set_csrf(response, s)


@router.post("/auth/register", response_model=MeOut, status_code=201, summary="Create an account (signs you in)")
async def register(body: RegisterIn, request: Request, response: Response, db: DB, s: SettingsDep) -> MeOut:
    await rate_limit(request, "register", client_ip(request) or "?", s.rate_register_per_minute, 60)
    tokens = await svc.register(
        db, s, email=body.email, password=body.password, display_name=body.display_name, client=_client(request, s)
    )
    _set_session_cookies(response, tokens, s)
    return await _me(db, tokens.user.id, tokens.user)


@router.post("/auth/login", response_model=MeOut, summary="Sign in")
async def login(body: LoginIn, request: Request, response: Response, db: DB, s: SettingsDep) -> MeOut:
    await rate_limit(request, "login", client_ip(request) or "?", s.rate_login_per_minute, 60)
    tokens = await svc.login(db, s, email=body.email, password=body.password, client=_client(request, s))
    _set_session_cookies(response, tokens, s)
    return await _me(db, tokens.user.id, tokens.user)


@router.post("/auth/refresh", status_code=204, summary="Rotate the refresh token and issue a new access token")
async def refresh(request: Request, response: Response, db: DB, s: SettingsDep) -> None:
    tokens = await svc.refresh(db, s, refresh_token=request.cookies.get(REFRESH_COOKIE), client=_client(request, s))
    _set_session_cookies(response, tokens, s)


@router.post("/auth/logout", status_code=204, summary="Sign out (revokes this session)")
async def logout(response: Response, db: DB, me: Authed) -> None:
    await svc.logout(db, session_id=me.session_id, user_id=me.id)
    _clear(response)


@router.get("/auth/me", response_model=MeOut, summary="Current user and their workspaces")
async def me(db: DB, me: Authed) -> MeOut:
    return await _me(db, me.id, me.user)


@router.patch("/users/me", response_model=UserOut, summary="Update your profile")
async def update_me(body: UpdateMeIn, db: DB, me: Authed) -> UserOut:
    user = await db.merge(me.user)
    user.display_name = body.display_name
    await db.commit()
    return UserOut.model_validate(user)


@router.post("/users/me/password", status_code=204, summary="Change password (signs out other sessions)")
async def change_password(body: ChangePasswordIn, db: DB, me: Authed) -> None:
    user = await db.merge(me.user)
    await svc.change_password(
        db, user=user, current_session=me.session_id, current=body.current_password, new=body.new_password
    )
