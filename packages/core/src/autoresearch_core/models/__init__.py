"""ORM models. Importing this package registers every table on ``Base.metadata`` (used by Alembic)."""

from autoresearch_core.models.audit import AuditLog, AuditOutcome
from autoresearch_core.models.auth import AuthSession, UserIdentity
from autoresearch_core.models.identity import User, Workspace, WorkspaceMember, WorkspaceRole
from autoresearch_core.models.ops import IdempotencyKey, Outbox
from autoresearch_core.models.projects import (
    Dataset,
    DatasetProfile,
    DatasetSource,
    DatasetVersion,
    Project,
    VersionStatus,
)

__all__ = [
    "AuditLog",
    "AuditOutcome",
    "AuthSession",
    "Dataset",
    "DatasetProfile",
    "DatasetSource",
    "DatasetVersion",
    "IdempotencyKey",
    "Outbox",
    "Project",
    "User",
    "UserIdentity",
    "VersionStatus",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceRole",
]
