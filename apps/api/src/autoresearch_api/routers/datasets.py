"""Datasets and versions: streamed upload, listing, profile, preview, download (docs/SYSTEM_DESIGN.md §2).

Upload contract: the request body *is* the file (``Content-Type: text/csv``), so it can be streamed to disk with a
hard byte limit and hashed on the way; name and description are query parameters; the original filename travels in
``X-Filename`` (URL-encoded) and is used for display only.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError

from autoresearch_api.deps import DB, Authed, SettingsDep, rate_limit, tenant_context
from autoresearch_api.errors import ApiError
from autoresearch_api.routers.projects import load_project
from autoresearch_api.schemas import (
    DatasetOut,
    DatasetUpdateIn,
    Page,
    PreviewOut,
    ProfileOut,
    UploadOut,
    UploadParams,
    VersionOut,
)
from autoresearch_core.audit import audit
from autoresearch_core.jobs import add_outbox_job, producer
from autoresearch_core.models import Dataset, DatasetProfile, DatasetVersion, IdempotencyKey, Outbox, VersionStatus
from autoresearch_core.settings import Settings
from autoresearch_core.storage import workspace_prefix
from autoresearch_core.tenancy import Action, NotFound, TenantContext
from autoresearch_core.text import decode_cursor, encode_cursor, sanitize_filename

router = APIRouter(tags=["datasets"])
Limit = Annotated[int, Query(ge=1, le=100)]

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt"}
ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "text/plain",
    "text/tab-separated-values",
    "application/csv",
    "application/vnd.ms-excel",
    "application/octet-stream",
}
# File signatures that are never CSV: zip/xlsx/docx, gzip, pdf, ELF, Windows PE, xls (OLE), 7z, rar, png, jpeg.
BAD_MAGIC = (
    b"PK\x03\x04",
    b"\x1f\x8b",
    b"%PDF",
    b"\x7fELF",
    b"MZ",
    b"\xd0\xcf\x11\xe0",
    b"7z\xbc\xaf",
    b"Rar!",
    b"\x89PNG",
    b"\xff\xd8\xff",
)
CHUNK = 1 << 20


# ------------------------------------------------------------------------------------------- loaders


async def load_dataset(db: DB, user_id: uuid.UUID, dataset_id: uuid.UUID) -> tuple[Dataset, TenantContext]:
    ds = await db.get(Dataset, dataset_id)
    if ds is None or ds.deleted_at is not None:
        raise NotFound()
    return ds, await tenant_context(db, user_id, ds.workspace_id)


async def load_version(
    db: DB, user_id: uuid.UUID, version_id: uuid.UUID
) -> tuple[DatasetVersion, Dataset, TenantContext]:
    v = await db.get(DatasetVersion, version_id)
    if v is None:
        raise NotFound()
    ds, ctx = await load_dataset(db, user_id, v.dataset_id)
    return v, ds, ctx


async def _latest_versions(db: DB, datasets: list[Dataset]) -> dict[uuid.UUID, DatasetVersion]:
    if not datasets:
        return {}
    pairs = [(d.id, d.latest_version) for d in datasets]
    rows = (
        await db.scalars(
            select(DatasetVersion).where(
                or_(*[and_(DatasetVersion.dataset_id == i, DatasetVersion.version == n) for i, n in pairs])
            )
        )
    ).all()
    return {r.dataset_id: r for r in rows}


def _dataset_out(ds: Dataset, latest: DatasetVersion | None) -> DatasetOut:
    out = DatasetOut.model_validate(ds)
    out.latest = VersionOut.model_validate(latest) if latest else None
    return out


# ------------------------------------------------------------------------------------------- upload


class _Spooled:
    def __init__(self, path: Path, size: int, sha256: str, head: bytes):
        self.path, self.size, self.sha256, self.head = path, size, sha256, head


async def _receive_file(request: Request, s: Settings, tmpdir: str) -> _Spooled:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > s.upload_max_bytes:
        raise ApiError(413, "payload_too_large", f"The file is larger than {s.upload_max_bytes // (1024 * 1024)} MB.")
    path = Path(tmpdir) / "upload.bin"
    digest, size, head = hashlib.sha256(), 0, b""
    with path.open("wb") as fh:
        async for chunk in request.stream():
            if not chunk:
                continue
            size += len(chunk)
            if size > s.upload_max_bytes:  # enforced while streaming: Content-Length can lie or be absent
                raise ApiError(
                    413, "payload_too_large", f"The file is larger than {s.upload_max_bytes // (1024 * 1024)} MB."
                )
            if len(head) < 65536:
                head += chunk[: 65536 - len(head)]
            digest.update(chunk)
            fh.write(chunk)
    return _Spooled(path, size, digest.hexdigest(), head)


def _check_file(filename: str, content_type: str, spooled: _Spooled) -> None:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ApiError(400, "unsupported_file_type", "Upload a .csv, .tsv or .txt file.")
    if content_type.split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
        raise ApiError(400, "unsupported_file_type", f"Content-Type '{content_type}' is not accepted for datasets.")
    if spooled.size == 0:
        raise ApiError(400, "empty_file", "The file is empty.")
    if spooled.head.startswith(BAD_MAGIC) or b"\x00" in spooled.head:
        raise ApiError(
            400,
            "unsupported_file_type",
            "This is not a text CSV file (it looks like a binary, archive or spreadsheet file).",
        )


async def _create_version(
    request: Request,
    db: DB,
    s: Settings,
    me: Authed,
    ctx: TenantContext,
    *,
    project_id: uuid.UUID,
    dataset: Dataset | None,
    params: UploadParams | None,
    x_filename: str | None,
    idempotency_key: str | None,
) -> JSONResponse:
    ctx.require(Action.write)
    await rate_limit(request, "upload", str(me.id), s.rate_upload_per_hour, 3600)
    filename = sanitize_filename(unquote(x_filename) if x_filename else None)
    content_type = request.headers.get("content-type", "application/octet-stream")

    with tempfile.TemporaryDirectory(prefix="ar-upload-") as tmp:
        spooled = await _receive_file(request, s, tmp)
        _check_file(filename, content_type, spooled)

        request_hash = hashlib.sha256(
            json.dumps(
                [
                    str(project_id),
                    str(dataset.id) if dataset else None,
                    params.model_dump() if params else None,
                    spooled.sha256,
                ]
            ).encode()
        ).hexdigest()
        if idempotency_key:
            prior = await db.scalar(
                select(IdempotencyKey).where(
                    IdempotencyKey.workspace_id == ctx.workspace_id, IdempotencyKey.key == idempotency_key
                )
            )
            if prior is not None:
                if prior.request_hash != request_hash:
                    raise ApiError(
                        409, "idempotency_conflict", "This Idempotency-Key was already used for a different request."
                    )
                return JSONResponse(prior.response, status_code=prior.status_code)

        if dataset is None:
            assert params is not None
            dataset = Dataset(
                workspace_id=ctx.workspace_id,
                project_id=project_id,
                name=params.name,
                description=params.description,
                created_by=me.id,
                latest_version=0,
            )
            db.add(dataset)
            try:
                await db.flush()
            except IntegrityError as exc:
                await db.rollback()
                raise ApiError(
                    409,
                    "name_taken",
                    "A dataset with this name already exists in the project. Upload a new version of it instead.",
                ) from exc
        else:
            await db.refresh(dataset, with_for_update=True)  # serialise version numbering

        dataset.latest_version += 1
        key = f"{workspace_prefix(ctx.workspace_id)}datasets/{dataset.id}/v{dataset.latest_version}/{uuid.uuid4()}"
        version = DatasetVersion(
            workspace_id=ctx.workspace_id,
            dataset_id=dataset.id,
            version=dataset.latest_version,
            sha256=spooled.sha256,
            storage_key=key,
            original_filename=filename,
            size_bytes=spooled.size,
            content_type="text/csv",
            status=VersionStatus.validating,
            created_by=me.id,
        )
        db.add(version)
        await db.flush()
        storage = request.app.state.resources.storage
        with spooled.path.open("rb") as fh:  # stored before commit: a failed upload leaves no dangling row
            await asyncio.to_thread(storage.put, ctx.workspace_id, key, fh, "text/csv")

    job = add_outbox_job(db, "dataset.validate_profile", {"version_id": str(version.id)})
    audit(
        db,
        "dataset.upload",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="dataset_version",
        resource_id=version.id,
        dataset_id=str(dataset.id),
        version=version.version,
        size_bytes=spooled.size,
        sha256=spooled.sha256,
    )
    await db.flush()
    await db.refresh(dataset)
    await db.refresh(version)
    body = UploadOut(dataset=_dataset_out(dataset, version), version=VersionOut.model_validate(version))
    payload: dict[str, Any] = body.model_dump(mode="json")
    if idempotency_key:
        db.add(
            IdempotencyKey(
                workspace_id=ctx.workspace_id,
                key=idempotency_key,
                request_hash=request_hash,
                status_code=202,
                response=payload,
            )
        )
    await db.commit()
    await _dispatch_now(db, job.id, "dataset.validate_profile", {"version_id": str(version.id)})
    return JSONResponse(payload, status_code=202, headers={"Location": f"/api/v1/dataset-versions/{version.id}"})


async def _dispatch_now(db: DB, outbox_id: int, task: str, payload: dict[str, Any]) -> None:
    """Best-effort immediate send; the periodic dispatcher retries if this fails."""
    try:
        await asyncio.to_thread(producer().send_task, task, kwargs=payload)
    except Exception:  # noqa: BLE001
        return
    row = await db.get(Outbox, outbox_id)
    if row is not None and row.dispatched_at is None:
        row.dispatched_at = datetime.now(UTC)
        await db.commit()


UPLOAD_DOC = {
    "requestBody": {"required": True, "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}},
}


@router.post(
    "/projects/{project_id}/datasets",
    response_model=UploadOut,
    status_code=202,
    summary="Upload a new dataset (body = CSV file)",
    openapi_extra=UPLOAD_DOC,
)
async def upload_dataset(
    project_id: uuid.UUID,
    request: Request,
    db: DB,
    s: SettingsDep,
    me: Authed,
    name: Annotated[str, Query(min_length=1, max_length=120)],
    description: Annotated[str | None, Query(max_length=2000)] = None,
    x_filename: Annotated[str | None, Header(max_length=400)] = None,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
) -> JSONResponse:
    project, ctx = await load_project(db, me.id, project_id)
    params = UploadParams(name=name, description=description)
    return await _create_version(
        request,
        db,
        s,
        me,
        ctx,
        project_id=project.id,
        dataset=None,
        params=params,
        x_filename=x_filename,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=UploadOut,
    status_code=202,
    summary="Upload a new version of a dataset (body = CSV file)",
    openapi_extra=UPLOAD_DOC,
)
async def upload_version(
    dataset_id: uuid.UUID,
    request: Request,
    db: DB,
    s: SettingsDep,
    me: Authed,
    x_filename: Annotated[str | None, Header(max_length=400)] = None,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
) -> JSONResponse:
    ds, ctx = await load_dataset(db, me.id, dataset_id)
    return await _create_version(
        request,
        db,
        s,
        me,
        ctx,
        project_id=ds.project_id,
        dataset=ds,
        params=None,
        x_filename=x_filename,
        idempotency_key=idempotency_key,
    )


# ------------------------------------------------------------------------------------------- read


@router.get("/projects/{project_id}/datasets", response_model=Page[DatasetOut])
async def list_datasets(
    project_id: uuid.UUID,
    db: DB,
    me: Authed,
    limit: Limit = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> Page[DatasetOut]:
    project, ctx = await load_project(db, me.id, project_id)
    ctx.require(Action.read)
    q = select(Dataset).where(
        Dataset.project_id == project.id, Dataset.workspace_id == ctx.workspace_id, Dataset.deleted_at.is_(None)
    )
    if cursor:
        ts, rid = decode_cursor(cursor)
        q = q.where(or_(Dataset.created_at < ts, and_(Dataset.created_at == ts, Dataset.id < rid)))
    rows = list((await db.scalars(q.order_by(Dataset.created_at.desc(), Dataset.id.desc()).limit(limit + 1))).all())
    more = len(rows) > limit
    rows = rows[:limit]
    latest = await _latest_versions(db, rows)
    return Page(
        items=[_dataset_out(d, latest.get(d.id)) for d in rows],
        next_cursor=encode_cursor(rows[-1].created_at, rows[-1].id) if more else None,
    )


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
async def get_dataset(dataset_id: uuid.UUID, db: DB, me: Authed) -> DatasetOut:
    ds, ctx = await load_dataset(db, me.id, dataset_id)
    ctx.require(Action.read)
    return _dataset_out(ds, (await _latest_versions(db, [ds])).get(ds.id))


@router.patch("/datasets/{dataset_id}", response_model=DatasetOut)
async def update_dataset(dataset_id: uuid.UUID, body: DatasetUpdateIn, db: DB, me: Authed) -> DatasetOut:
    ds, ctx = await load_dataset(db, me.id, dataset_id)
    ctx.require(Action.write)
    changes = body.model_dump(exclude_unset=True)
    for field in ("name", "description"):
        if field in changes:
            setattr(ds, field, changes[field])
    audit(
        db,
        "dataset.update",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="dataset",
        resource_id=ds.id,
        fields=sorted(changes),
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError(409, "name_taken", "A dataset with this name already exists in the project.") from exc
    await db.refresh(ds)
    return _dataset_out(ds, (await _latest_versions(db, [ds])).get(ds.id))


@router.delete("/datasets/{dataset_id}", status_code=204, summary="Soft delete (admins); purged after retention")
async def delete_dataset(dataset_id: uuid.UUID, db: DB, me: Authed) -> None:
    ds, ctx = await load_dataset(db, me.id, dataset_id)
    ctx.require(Action.delete)
    ds.deleted_at = datetime.now(UTC)
    audit(db, "dataset.delete", actor=me.id, workspace_id=ctx.workspace_id, resource_type="dataset", resource_id=ds.id)
    await db.commit()


@router.get("/datasets/{dataset_id}/versions", response_model=list[VersionOut])
async def list_versions(dataset_id: uuid.UUID, db: DB, me: Authed) -> list[VersionOut]:
    ds, ctx = await load_dataset(db, me.id, dataset_id)
    ctx.require(Action.read)
    rows = (
        await db.scalars(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == ds.id, DatasetVersion.workspace_id == ctx.workspace_id)
            .order_by(DatasetVersion.version.desc())
        )
    ).all()
    return [VersionOut.model_validate(v) for v in rows]


@router.get("/dataset-versions/{version_id}", response_model=VersionOut)
async def get_version(version_id: uuid.UUID, db: DB, me: Authed) -> VersionOut:
    v, _, ctx = await load_version(db, me.id, version_id)
    ctx.require(Action.read)
    return VersionOut.model_validate(v)


async def _profile_row(db: DB, v: DatasetVersion) -> DatasetProfile:
    if v.status != VersionStatus.ready:
        raise ApiError(409, "not_ready", f"The dataset version is {v.status.value}; the profile is not available.")
    row = await db.scalar(
        select(DatasetProfile)
        .where(DatasetProfile.dataset_version_id == v.id, DatasetProfile.workspace_id == v.workspace_id)
        .order_by(DatasetProfile.created_at.desc())
        .limit(1)
    )
    if row is None:
        raise ApiError(409, "not_ready", "The profile is not available yet.")
    return row


@router.get("/dataset-versions/{version_id}/profile", response_model=ProfileOut)
async def get_profile(version_id: uuid.UUID, db: DB, me: Authed) -> ProfileOut:
    v, _, ctx = await load_version(db, me.id, version_id)
    ctx.require(Action.read)
    p = await _profile_row(db, v)
    return ProfileOut(
        dataset_version_id=v.id,
        profiler_version=p.profiler_version,
        quality_score=float(p.quality_score),
        quality_band=p.profile.get("quality_band", ""),
        quality_breakdown=p.quality_breakdown,
        profile=p.profile,
        created_at=p.created_at,
    )


@router.get("/dataset-versions/{version_id}/preview", response_model=PreviewOut)
async def get_preview(
    version_id: uuid.UUID,
    db: DB,
    me: Authed,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=99)] = 0,
) -> PreviewOut:
    v, _, ctx = await load_version(db, me.id, version_id)
    ctx.require(Action.read)
    p = await _profile_row(db, v)
    return PreviewOut(
        columns=p.preview["columns"],
        rows=p.preview["rows"][offset : offset + limit],
        total_rows=p.preview["total_rows"],
    )


@router.get("/dataset-versions/{version_id}/download", summary="Download the original file (members)")
async def download(version_id: uuid.UUID, db: DB, me: Authed, request: Request) -> StreamingResponse:
    v, _, ctx = await load_version(db, me.id, version_id)
    ctx.require(Action.write)
    storage = request.app.state.resources.storage
    body = await asyncio.to_thread(storage.open_stream, ctx.workspace_id, v.storage_key)
    audit(
        db,
        "dataset.download",
        actor=me.id,
        workspace_id=ctx.workspace_id,
        resource_type="dataset_version",
        resource_id=v.id,
    )
    await db.commit()

    def chunks() -> Iterator[bytes]:
        try:
            yield from body.iter_chunks(CHUNK)
        finally:
            body.close()

    ascii_name = v.original_filename.encode("ascii", "replace").decode().replace('"', "")
    disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(v.original_filename)}"
    return StreamingResponse(
        chunks(),
        media_type="text/csv",
        headers={"Content-Disposition": disposition, "Content-Length": str(v.size_bytes), "X-Content-SHA256": v.sha256},
    )
