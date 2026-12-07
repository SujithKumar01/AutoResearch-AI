"""Workspaces, members and the audit log. Every handler builds a TenantContext and checks the action."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from autoresearch_api.deps import DB, Authed, tenant_context
from autoresearch_api.errors import ApiError
from autoresearch_api.schemas import (
    AuditOut,
    MemberIn,
    MemberOut,
    MemberUpdateIn,
    Page,
    WorkspaceCreateIn,
    WorkspaceOut,
)
from autoresearch_core.audit import audit
from autoresearch_core.models import AuditLog, User, Workspace, WorkspaceMember, WorkspaceRole
from autoresearch_core.tenancy import RANK, Action, Forbidden, NotFound, TenantContext
from autoresearch_core.text import slugify

router = APIRouter(tags=["workspaces"])
Limit = Annotated[int, Query(ge=1, le=100)]


async def _workspace(db: DB, ctx: TenantContext) -> Workspace:
    ws = await db.get(Workspace, ctx.workspace_id)
    if ws is None or ws.deleted_at is not None:
        raise NotFound()
    return ws


@router.get("/workspaces", response_model=list[WorkspaceOut], summary="Workspaces you belong to")
async def list_workspaces(db: DB, me: Authed) -> list[WorkspaceOut]:
    rows = (
        await db.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == me.id, Workspace.deleted_at.is_(None))
            .order_by(Workspace.created_at)
        )
    ).all()
    return [WorkspaceOut(id=w.id, name=w.name, slug=w.slug, role=r, created_at=w.created_at) for w, r in rows]


@router.post("/workspaces", response_model=WorkspaceOut, status_code=201, summary="Create a workspace (you own it)")
async def create_workspace(body: WorkspaceCreateIn, db: DB, me: Authed) -> WorkspaceOut:
    ws = Workspace(name=body.name, slug=slugify(body.name), created_by=me.id)
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=me.id, role=WorkspaceRole.owner))
    audit(db, "workspace.create", actor=me.id, workspace_id=ws.id, resource_type="workspace", resource_id=ws.id)
    await db.commit()
    return WorkspaceOut(id=ws.id, name=ws.name, slug=ws.slug, role=WorkspaceRole.owner, created_at=ws.created_at)


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceOut)
async def get_workspace(workspace_id: uuid.UUID, db: DB, me: Authed) -> WorkspaceOut:
    ctx = await tenant_context(db, me.id, workspace_id)
    ws = await _workspace(db, ctx)
    return WorkspaceOut(id=ws.id, name=ws.name, slug=ws.slug, role=ctx.role, created_at=ws.created_at)


@router.get("/workspaces/{workspace_id}/members", response_model=list[MemberOut])
async def list_members(workspace_id: uuid.UUID, db: DB, me: Authed) -> list[MemberOut]:
    ctx = await tenant_context(db, me.id, workspace_id)
    ctx.require(Action.read)
    rows = (
        await db.execute(
            select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == ctx.workspace_id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [
        MemberOut(user_id=u.id, email=u.email, display_name=u.display_name, role=m.role, created_at=m.created_at)
        for m, u in rows
    ]


def _guard_role_change(ctx: TenantContext, target_role: WorkspaceRole, new_role: WorkspaceRole | None) -> None:
    """Admins manage members and admins; only owners grant or remove the owner role."""
    ctx.require(Action.manage_members)
    touches_owner = target_role == WorkspaceRole.owner or new_role == WorkspaceRole.owner
    if touches_owner:
        ctx.require(Action.manage_owners)
    if new_role is not None and RANK[new_role] > RANK[ctx.role]:
        raise Forbidden(Action.manage_owners, ctx.role)


@router.post("/workspaces/{workspace_id}/members", response_model=MemberOut, status_code=201)
async def add_member(workspace_id: uuid.UUID, body: MemberIn, db: DB, me: Authed) -> MemberOut:
    ctx = await tenant_context(db, me.id, workspace_id)
    _guard_role_change(ctx, WorkspaceRole.viewer, body.role)
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        raise ApiError(404, "user_not_found", "No account uses that email. Ask them to sign up first.")
    member = WorkspaceMember(workspace_id=ctx.workspace_id, user_id=user.id, role=body.role)
    db.add(member)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise ApiError(409, "already_member", "That person is already a member.") from exc
    audit(
        db,
        "member.add",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="user",
        resource_id=user.id,
        role=body.role.value,
    )
    await db.commit()
    return MemberOut(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        created_at=member.created_at,
    )


async def _member(db: DB, ctx: TenantContext, user_id: uuid.UUID) -> WorkspaceMember:
    m = await db.get(WorkspaceMember, (ctx.workspace_id, user_id))
    if m is None:
        raise NotFound()
    return m


async def _commit_membership(db: DB) -> None:
    try:
        await db.commit()
    except Exception as exc:  # the deferred trigger refuses to leave a workspace without an owner
        await db.rollback()
        if "at least one owner" in str(exc):
            raise ApiError(409, "last_owner", "A workspace must keep at least one owner.") from exc
        raise


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=MemberOut)
async def update_member(
    workspace_id: uuid.UUID, user_id: uuid.UUID, body: MemberUpdateIn, db: DB, me: Authed
) -> MemberOut:
    ctx = await tenant_context(db, me.id, workspace_id)
    m = await _member(db, ctx, user_id)
    _guard_role_change(ctx, m.role, body.role)
    old, m.role = m.role, body.role
    audit(
        db,
        "member.role_change",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="user",
        resource_id=user_id,
        before=old.value,
        after=body.role.value,
    )
    await _commit_membership(db)
    user = await db.get(User, user_id)
    assert user is not None
    return MemberOut(
        user_id=user.id, email=user.email, display_name=user.display_name, role=m.role, created_at=m.created_at
    )


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=204)
async def remove_member(workspace_id: uuid.UUID, user_id: uuid.UUID, db: DB, me: Authed) -> None:
    ctx = await tenant_context(db, me.id, workspace_id)
    m = await _member(db, ctx, user_id)
    if user_id != me.id:  # anyone may leave; removing others needs admin (owner for owners)
        _guard_role_change(ctx, m.role, None)
    await db.delete(m)
    audit(
        db,
        "member.remove",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="user",
        resource_id=user_id,
        role=m.role.value,
    )
    await _commit_membership(db)


@router.get("/workspaces/{workspace_id}/audit-logs", response_model=Page[AuditOut], summary="Audit trail (admins)")
async def audit_logs(
    workspace_id: uuid.UUID,
    db: DB,
    me: Authed,
    limit: Limit = 50,
    before_id: Annotated[int | None, Query(ge=1)] = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[AuditOut]:
    ctx = await tenant_context(db, me.id, workspace_id)
    ctx.require(Action.read_audit)
    q = select(AuditLog).where(AuditLog.workspace_id == ctx.workspace_id)
    if before_id:
        q = q.where(AuditLog.id < before_id)
    if action:
        q = q.where(AuditLog.action == action)
    rows = (await db.scalars(q.order_by(AuditLog.id.desc()).limit(limit + 1))).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return Page(items=[AuditOut.model_validate(r) for r in rows], next_cursor=str(rows[-1].id) if more else None)


@router.get("/workspaces/{workspace_id}/stats", summary="Counts for the dashboard")
async def stats(workspace_id: uuid.UUID, db: DB, me: Authed) -> dict[str, int]:
    from autoresearch_core.models import Dataset, Project

    ctx = await tenant_context(db, me.id, workspace_id)
    projects = await db.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.workspace_id == ctx.workspace_id, Project.deleted_at.is_(None))
    )
    datasets = await db.scalar(
        select(func.count())
        .select_from(Dataset)
        .where(Dataset.workspace_id == ctx.workspace_id, Dataset.deleted_at.is_(None))
    )
    members = await db.scalar(
        select(func.count()).select_from(WorkspaceMember).where(WorkspaceMember.workspace_id == ctx.workspace_id)
    )
    return {"projects": int(projects or 0), "datasets": int(datasets or 0), "members": int(members or 0)}
