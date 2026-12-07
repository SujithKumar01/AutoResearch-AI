"""Background tasks. Every task is idempotent: the broker may deliver a job more than once."""

from __future__ import annotations

import socket
import tempfile
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from autoresearch_core.db import make_sync_engine, make_sync_sessionmaker
from autoresearch_core.jobs import dispatch_pending
from autoresearch_core.logging import bind_context, get_logger
from autoresearch_core.models import DatasetProfile, DatasetVersion, VersionStatus
from autoresearch_core.settings import get_settings
from autoresearch_core.storage import ObjectStorage
from autoresearch_worker.celery_app import celery_app
from autoresearch_worker.profiling import PROFILER_VERSION, DatasetRejected, Limits, profile_file

log = get_logger(__name__)


@lru_cache(maxsize=1)
def _sessions() -> sessionmaker[Session]:
    return make_sync_sessionmaker(make_sync_engine(get_settings().database_url.get_secret_value()))


@lru_cache(maxsize=1)
def _storage() -> ObjectStorage:
    return ObjectStorage.from_settings(get_settings())


@celery_app.task(name="system.ping")
def ping() -> dict[str, str]:
    """Round-trip check used by readiness tests and `make worker-ping`."""
    reply = {"pong": "ok", "worker": socket.gethostname(), "ts": datetime.now(UTC).isoformat()}
    log.info("ping", worker=reply["worker"])
    return reply


@celery_app.task(name="system.dispatch_outbox")
def dispatch_outbox() -> int:
    """Periodic safety net: sends jobs whose immediate dispatch failed (runs every 30 s on the default worker)."""
    with _sessions()() as session:
        sent = dispatch_pending(session)
    if sent:
        log.info("outbox_dispatched", count=sent)
    return sent


@celery_app.task(name="dataset.validate_profile", soft_time_limit=10 * 60, time_limit=15 * 60)
def validate_profile(version_id: str) -> dict[str, str]:
    """Validate an uploaded file and store its profile. Never modifies the original object."""
    vid = uuid.UUID(version_id)
    settings = get_settings()
    with _sessions()() as session:
        version = session.get(DatasetVersion, vid, with_for_update=True)
        if version is None:
            log.warning("version_missing", version_id=version_id)
            return {"status": "missing"}
        bind_context(workspace_id=str(version.workspace_id))
        if version.status in (VersionStatus.ready, VersionStatus.rejected):
            return {"status": version.status.value}  # already processed (duplicate delivery)
        version.status = VersionStatus.validating
        session.commit()
        workspace_id, storage_key = version.workspace_id, version.storage_key

    limits = Limits(max_rows=settings.upload_max_rows, max_columns=settings.upload_max_columns)
    with tempfile.TemporaryDirectory(prefix="ar-profile-") as tmp:
        path = Path(tmp) / "data.csv"
        path.write_bytes(_storage().get_bytes(workspace_id, storage_key))
        try:
            result = profile_file(path, limits)
            outcome: dict[str, str] = {"status": "ready"}
        except DatasetRejected as exc:
            result, outcome = None, {"status": "rejected", "code": exc.code}
            rejection = {"code": exc.code, "detail": exc.detail}
        except Exception as exc:
            log.error("profiling_failed", version_id=version_id, exc_info=exc)
            result, outcome = None, {"status": "rejected", "code": "profiling_failed"}
            rejection = {
                "code": "profiling_failed",
                "detail": "The file could not be profiled. Check that it is a well-formed CSV table.",
            }

    with _sessions()() as session:
        version = session.get(DatasetVersion, vid, with_for_update=True)
        assert version is not None
        if result is None:
            version.status, version.rejection = VersionStatus.rejected, rejection
            log.info("dataset_rejected", version_id=version_id, code=outcome["code"])
        else:
            exists = session.scalar(
                select(DatasetProfile.id).where(
                    DatasetProfile.dataset_version_id == vid, DatasetProfile.profiler_version == PROFILER_VERSION
                )
            )
            if exists is None:
                session.add(
                    DatasetProfile(
                        workspace_id=version.workspace_id,
                        dataset_version_id=vid,
                        profiler_version=PROFILER_VERSION,
                        profile=result.profile,
                        quality_score=result.quality_score,
                        quality_breakdown=result.quality_breakdown,
                        preview=result.preview,
                    )
                )
            version.status = VersionStatus.ready
            version.encoding, version.delimiter = result.encoding, result.delimiter
            version.n_rows, version.n_columns, version.schema = result.n_rows, result.n_columns, result.schema
            log.info(
                "dataset_profiled",
                version_id=version_id,
                rows=result.n_rows,
                columns=result.n_columns,
                quality=result.quality_score,
            )
        session.commit()
    return outcome
