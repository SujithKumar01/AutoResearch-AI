"""Projects: list (cursor pagination), create, read, update, soft delete."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError

from autoresearch_api.deps import DB, Authed, tenant_context
from autoresearch_api.errors import ApiError
from autoresearch_api.schemas import Page, ProjectCreateIn, ProjectOut, ProjectUpdateIn
from autoresearch_core.audit import audit
from autoresearch_core.models import Project
from autoresearch_core.tenancy import Action, NotFound, TenantContext
from autoresearch_core.text import decode_cursor, encode_cursor

router = APIRouter(tags=["projects"])
Limit = Annotated[int, Query(ge=1, le=100)]


async def load_project(db: DB, user_id: uuid.UUID, project_id: uuid.UUID) -> tuple[Project, TenantContext]:
    """Flat routes: find the project, then check the caller belongs to its workspace (else 404)."""
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise NotFound()
    ctx = await tenant_context(db, user_id, project.workspace_id)
    return project, ctx


def _name_conflict(exc: IntegrityError) -> ApiError:
    return ApiError(409, "name_taken", "A project with this name already exists in the workspace.")


@router.get("/workspaces/{workspace_id}/projects", response_model=Page[ProjectOut])
async def list_projects(
    workspace_id: uuid.UUID,
    db: DB,
    me: Authed,
    limit: Limit = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
) -> Page[ProjectOut]:
    ctx = await tenant_context(db, me.id, workspace_id)
    ctx.require(Action.read)
    q = select(Project).where(Project.workspace_id == ctx.workspace_id, Project.deleted_at.is_(None))
    if not include_archived:
        q = q.where(Project.archived_at.is_(None))
    if cursor:
        ts, rid = decode_cursor(cursor)
        q = q.where(or_(Project.created_at < ts, and_(Project.created_at == ts, Project.id < rid)))
    rows = (await db.scalars(q.order_by(Project.created_at.desc(), Project.id.desc()).limit(limit + 1))).all()
    more = len(rows) > limit
    rows = rows[:limit]
    nxt = encode_cursor(rows[-1].created_at, rows[-1].id) if more else None
    return Page(items=[ProjectOut.model_validate(p) for p in rows], next_cursor=nxt)


@router.post("/workspaces/{workspace_id}/projects", response_model=ProjectOut, status_code=201)
async def create_project(workspace_id: uuid.UUID, body: ProjectCreateIn, db: DB, me: Authed) -> ProjectOut:
    ctx = await tenant_context(db, me.id, workspace_id)
    ctx.require(Action.write)
    project = Project(workspace_id=ctx.workspace_id, name=body.name, description=body.description, created_by=me.id)
    db.add(project)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise _name_conflict(exc) from exc
    audit(
        db,
        "project.create",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="project",
        resource_id=project.id,
    )
    await db.commit()
    await db.refresh(project)
    return ProjectOut.model_validate(project)


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, db: DB, me: Authed) -> ProjectOut:
    project, ctx = await load_project(db, me.id, project_id)
    ctx.require(Action.read)
    return ProjectOut.model_validate(project)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def update_project(project_id: uuid.UUID, body: ProjectUpdateIn, db: DB, me: Authed) -> ProjectOut:
    project, ctx = await load_project(db, me.id, project_id)
    ctx.require(Action.write)
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes:
        project.name = changes["name"]
    if "description" in changes:
        project.description = changes["description"]
    if "archived" in changes:
        project.archived_at = datetime.now(UTC) if changes["archived"] else None
    audit(
        db,
        "project.update",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="project",
        resource_id=project.id,
        fields=sorted(changes),
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise _name_conflict(exc) from exc
    await db.refresh(project)
    return ProjectOut.model_validate(project)


@router.delete("/projects/{project_id}", status_code=204, summary="Soft delete (admins)")
async def delete_project(project_id: uuid.UUID, db: DB, me: Authed) -> None:
    project, ctx = await load_project(db, me.id, project_id)
    ctx.require(Action.delete)
    project.deleted_at = datetime.now(UTC)
    audit(
        db,
        "project.delete",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="project",
        resource_id=project.id,
    )
    await db.commit()
