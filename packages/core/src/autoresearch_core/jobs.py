"""Enqueueing background jobs reliably: transactional outbox + a Celery *producer* (no worker code imported).

1. In the same database transaction as the rows a job refers to, call ``add_outbox_job``.
2. After commit, call ``dispatch_pending`` (best effort, immediately). A periodic task on the default worker
   dispatches anything left behind (crash between commit and send, broker briefly down).
Tasks must be idempotent: a job can be delivered more than once.
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from celery import Celery
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from autoresearch_core.context import current_request_id
from autoresearch_core.logging import get_logger
from autoresearch_core.models.ops import Outbox
from autoresearch_core.settings import get_settings

log = get_logger(__name__)
MAX_ATTEMPTS = 20

QUEUES = ("ml", "agent", "default")
# Task-name prefix -> queue. Shared by the producer (API) and the workers, so they can never disagree.
ROUTES: dict[str, dict[str, str]] = {
    "engine.*": {"queue": "ml"},
    "agent.*": {"queue": "agent"},
    "dataset.*": {"queue": "default"},
    "report.*": {"queue": "default"},
    "system.*": {"queue": "default"},
}


@lru_cache(maxsize=1)
def producer() -> Celery:
    url = get_settings().redis_url.get_secret_value()
    app = Celery("autoresearch-producer", broker=url, backend=url)
    app.conf.update(
        task_routes=ROUTES,
        task_default_queue="default",
        task_serializer="json",
        accept_content=["json"],
        broker_connection_retry_on_startup=True,
        broker_transport_options={"visibility_timeout": 4 * 3600},
    )
    return app


def add_outbox_job(session: Any, task_name: str, payload: dict[str, Any]) -> Outbox:
    """Works with sync and async sessions (``session.add`` is synchronous on both)."""
    row = Outbox(task_name=task_name, payload=payload, request_id=current_request_id())
    session.add(row)
    return row


def dispatch_pending(session: Session, *, limit: int = 100) -> int:
    """Send undispatched jobs to the broker. Uses SKIP LOCKED so several dispatchers never double-send a row."""
    rows = session.scalars(
        select(Outbox)
        .where(Outbox.dispatched_at.is_(None), Outbox.attempts < MAX_ATTEMPTS)
        .order_by(Outbox.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    sent = 0
    for row in rows:
        try:
            headers = {"request_id": row.request_id} if row.request_id else {}
            producer().send_task(row.task_name, kwargs=row.payload, headers=headers)
            row.dispatched_at = datetime.now(UTC)
            sent += 1
        except Exception as exc:  # noqa: BLE001  broker down: keep the row, try again later
            row.attempts += 1
            log.warning("outbox_dispatch_failed", outbox_id=row.id, task=row.task_name, error=type(exc).__name__)
    session.commit()
    return sent


def mark_dispatched(session: Session, outbox_id: int) -> None:
    session.execute(update(Outbox).where(Outbox.id == outbox_id).values(dispatched_at=datetime.now(UTC)))
