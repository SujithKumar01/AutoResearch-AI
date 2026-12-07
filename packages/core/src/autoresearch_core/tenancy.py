"""Tenant context and role-based authorization (docs/SYSTEM_DESIGN.md §6).

Authorization is decided here, in the service layer, never only in the frontend. A user who is not a member of
a workspace gets "not found" (so existence is not leaked); a member whose role is too low gets "forbidden".
"""

from __future__ import annotations

import enum
import uuid
from dataclasses import dataclass

from autoresearch_core.models.identity import WorkspaceRole

RANK = {WorkspaceRole.viewer: 0, WorkspaceRole.member: 1, WorkspaceRole.admin: 2, WorkspaceRole.owner: 3}


class Action(enum.StrEnum):
    read = "read"  # projects, datasets, profiles, reports
    write = "write"  # create/upload/update, run experiments, approve plans
    delete = "delete"  # delete projects/datasets
    manage_members = "manage_members"
    read_audit = "read_audit"
    manage_owners = "manage_owners"  # grant/revoke owner, delete the workspace


MIN_ROLE = {
    Action.read: WorkspaceRole.viewer,
    Action.write: WorkspaceRole.member,
    Action.delete: WorkspaceRole.admin,
    Action.manage_members: WorkspaceRole.admin,
    Action.read_audit: WorkspaceRole.admin,
    Action.manage_owners: WorkspaceRole.owner,
}


class NotFound(Exception):
    """The resource does not exist *or* the caller cannot see it. Deliberately indistinguishable."""


class Forbidden(Exception):
    def __init__(self, action: Action, role: WorkspaceRole):
        super().__init__(f"role '{role.value}' cannot {action.value.replace('_', ' ')}")
        self.action, self.role = action, role


@dataclass(frozen=True)
class TenantContext:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    role: WorkspaceRole

    def can(self, action: Action) -> bool:
        return RANK[self.role] >= RANK[MIN_ROLE[action]]

    def require(self, action: Action) -> None:
        if not self.can(action):
            raise Forbidden(action, self.role)
