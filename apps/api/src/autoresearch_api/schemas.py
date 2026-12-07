"""Request and response models (the public API contract). Inputs reject unknown fields."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from autoresearch_core.models import VersionStatus, WorkspaceRole


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


# ------------------------------------------------------------------------------------------ auth / users


class RegisterIn(In):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)


class LoginIn(In):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(In):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UpdateMeIn(In):
    display_name: str = Field(min_length=1, max_length=80)


class UserOut(Out):
    id: uuid.UUID
    email: str
    display_name: str
    created_at: datetime


class WorkspaceSummary(Out):
    id: uuid.UUID
    name: str
    slug: str
    role: WorkspaceRole


class MeOut(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceSummary]


# ------------------------------------------------------------------------------------------ workspaces


class WorkspaceCreateIn(In):
    name: str = Field(min_length=1, max_length=80)


class WorkspaceOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    role: WorkspaceRole
    created_at: datetime


class MemberIn(In):
    email: EmailStr
    role: WorkspaceRole = WorkspaceRole.member


class MemberUpdateIn(In):
    role: WorkspaceRole


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: WorkspaceRole
    created_at: datetime


class AuditOut(Out):
    id: int
    action: str
    actor_user_id: uuid.UUID | None
    resource_type: str | None
    resource_id: uuid.UUID | None
    outcome: str
    request_id: str | None
    created_at: datetime
    metadata: dict[str, Any] = Field(validation_alias="metadata_")


# ------------------------------------------------------------------------------------------ projects


class ProjectCreateIn(In):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class ProjectUpdateIn(In):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    archived: bool | None = None


class ProjectOut(Out):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------------------------------ datasets


class DatasetUpdateIn(In):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class VersionOut(Out):
    """No storage key, bucket or path: those are internal (docs/API_DOCUMENTATION.md §1)."""

    id: uuid.UUID
    dataset_id: uuid.UUID
    version: int
    status: VersionStatus
    sha256: str
    original_filename: str
    size_bytes: int
    content_type: str
    encoding: str | None
    delimiter: str | None
    n_rows: int | None
    n_columns: int | None
    rejection: dict[str, Any] | None
    created_at: datetime


class DatasetOut(Out):
    id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    latest_version: int
    created_at: datetime
    updated_at: datetime
    latest: VersionOut | None = None


class UploadOut(BaseModel):
    dataset: DatasetOut
    version: VersionOut


class ProfileOut(BaseModel):
    dataset_version_id: uuid.UUID
    profiler_version: str
    quality_score: float
    quality_band: str
    quality_breakdown: list[dict[str, Any]]
    profile: dict[str, Any]
    created_at: datetime


class PreviewOut(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int


class UploadParams(In):
    """Query parameters of an upload (the body is the raw file)."""

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        if any(ord(ch) < 32 for ch in v):
            raise ValueError("must not contain control characters")
        return v
