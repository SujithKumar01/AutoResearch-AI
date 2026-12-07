"""Projects, datasets, dataset versions and profiles (docs/DATABASE_SCHEMA.md §2.2).

Every tenant-owned row carries ``workspace_id``. Child rows reference parents through composite foreign keys
``(parent_id, workspace_id)``, so a row can never point at another workspace's data, even with a service bug.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from autoresearch_core.db import Base
from autoresearch_core.models.identity import UUIDV7


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda e: [m.value for m in e])


class VersionStatus(enum.StrEnum):
    uploaded = "uploaded"
    validating = "validating"
    ready = "ready"
    rejected = "rejected"


class DatasetSource(enum.StrEnum):
    upload = "upload"
    benchmark = "benchmark"


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_projects_id_workspace"),
        Index(
            "uq_projects_workspace_name_live",
            "workspace_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_projects_workspace_created", "workspace_id", text("created_at DESC"), text("id DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUIDV7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_datasets_id_workspace"),
        ForeignKeyConstraint(
            ["project_id", "workspace_id"],
            ["projects.id", "projects.workspace_id"],
            name="fk_datasets_project_tenant",
            ondelete="CASCADE",
        ),
        Index(
            "uq_datasets_project_name_live",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_datasets_project_created", "project_id", text("created_at DESC"), text("id DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUIDV7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[DatasetSource] = mapped_column(
        _enum(DatasetSource, "dataset_source"), server_default=DatasetSource.upload.value
    )
    latest_version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    retention_days: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DatasetVersion(Base):
    """Immutable once ready. The original file is never modified (docs/SYSTEM_DESIGN.md §2.4)."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version"),
        UniqueConstraint("id", "workspace_id", name="uq_dataset_versions_id_workspace"),
        ForeignKeyConstraint(
            ["dataset_id", "workspace_id"],
            ["datasets.id", "datasets.workspace_id"],
            name="fk_dataset_versions_dataset_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_dataset_versions_workspace_sha", "workspace_id", "sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUIDV7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(Text)  # opaque; never returned by the API
    original_filename: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str] = mapped_column(Text)
    encoding: Mapped[str | None] = mapped_column(Text)
    delimiter: Mapped[str | None] = mapped_column(Text)
    n_rows: Mapped[int | None] = mapped_column(Integer)
    n_columns: Mapped[int | None] = mapped_column(Integer)
    schema: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    status: Mapped[VersionStatus] = mapped_column(
        _enum(VersionStatus, "version_status"), server_default=VersionStatus.uploaded.value
    )
    rejection: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DatasetProfile(Base):
    __tablename__ = "dataset_profiles"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "profiler_version"),
        ForeignKeyConstraint(
            ["dataset_version_id", "workspace_id"],
            ["dataset_versions.id", "dataset_versions.workspace_id"],
            name="fk_dataset_profiles_version_tenant",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUIDV7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    profiler_version: Mapped[str] = mapped_column(Text)
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)
    quality_score: Mapped[float] = mapped_column(Numeric(5, 2))
    quality_breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    preview: Mapped[dict[str, Any]] = mapped_column(JSONB)  # first rows, truncated and escaped
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
