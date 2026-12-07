"""Audit trail helper. Writes are part of the caller's transaction, so an action and its audit row commit together."""

from __future__ import annotations

import uuid
from typing import Any

from autoresearch_core.context import current_request_id
from autoresearch_core.models.audit import AuditLog, AuditOutcome


def audit(
    session: Any,
    action: str,
    *,
    actor: uuid.UUID | None,
    workspace_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    outcome: AuditOutcome = AuditOutcome.success,
    ip_hash: bytes | None = None,
    user_agent: str | None = None,
    **metadata: Any,
) -> None:
    session.add(
        AuditLog(
            action=action,
            actor_user_id=actor,
            workspace_id=workspace_id,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            request_id=current_request_id(),
            ip_hash=ip_hash,
            user_agent=(user_agent or "")[:300] or None,
            metadata_=metadata,
        )
    )
