"""Celery application: three queues with reliability settings (docs/SYSTEM_DESIGN.md §5).

Run one process per queue so training can never starve the agent or profiling:

    uv run celery -A autoresearch_worker.celery_app worker -Q ml      --concurrency 1 -n ml@%h
    uv run celery -A autoresearch_worker.celery_app worker -Q agent   --concurrency 4 -n agent@%h
    uv run celery -A autoresearch_worker.celery_app worker -Q default --concurrency 2 -n default@%h
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from celery import Celery, signals
from kombu.entity import Queue

from autoresearch_core.context import accept_or_create, request_id_var
from autoresearch_core.jobs import QUEUES, ROUTES
from autoresearch_core.logging import bind_context, clear_request_context, configure_logging, get_logger
from autoresearch_core.settings import Settings, get_settings

# Queues and routes are defined once, in autoresearch_core.jobs (shared with the API's producer).


def make_celery(settings: Settings | None = None) -> Celery:
    s = settings or get_settings()
    redis_url = s.redis_url.get_secret_value()
    app = Celery("autoresearch", broker=redis_url, backend=redis_url, include=["autoresearch_worker.tasks"])
    app.conf.update(
        task_queues=[Queue(q) for q in QUEUES],
        task_default_queue="default",
        task_routes=ROUTES,
        # Reliability: a job is acknowledged only after it finishes; a crashed worker's job is redelivered.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_transport_options={"visibility_timeout": 4 * 3600},  # longer than the longest ML job
        broker_connection_retry_on_startup=True,
        # Time limits (soft lets the task clean up; hard kills). ML tasks override per job budget.
        task_soft_time_limit=10 * 60,
        task_time_limit=15 * 60,
        result_expires=24 * 3600,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],  # never pickle: payloads are untrusted
        task_track_started=True,
        worker_send_task_events=True,
        enable_utc=True,
        timezone="UTC",
        # The default worker runs the embedded scheduler (`-B`): outbox safety net every 30 s.
        beat_schedule={"dispatch-outbox": {"task": "system.dispatch_outbox", "schedule": 30.0}},
        beat_schedule_filename=str(Path(tempfile.gettempdir()) / "autoresearch-celerybeat"),
    )
    return app


celery_app = make_celery()  # imported by the celery CLI (`-A autoresearch_worker.celery_app`)


@signals.setup_logging.connect
def _setup_logging(**_: Any) -> None:
    s = get_settings()
    configure_logging(service="worker", env=s.env, level=s.log_level, json=s.log_json)


@signals.before_task_publish.connect
def _propagate_request_id(headers: dict[str, Any] | None = None, **_: Any) -> None:
    if headers is not None and request_id_var.get():
        headers.setdefault("request_id", request_id_var.get())


def _incoming_request_id(task: Any) -> str | None:
    """Custom headers arrive as request attributes via the broker, or in ``request.headers`` when run eagerly."""
    if task is None:
        return None
    req = task.request
    value = getattr(req, "request_id", None) or (getattr(req, "headers", None) or {}).get("request_id")
    return str(value) if value else None


@signals.task_prerun.connect
def _bind_task_context(task_id: str | None = None, task: Any = None, **_: Any) -> None:
    rid = accept_or_create(_incoming_request_id(task))
    request_id_var.set(rid)
    bind_context(request_id=rid, task_id=task_id, task=getattr(task, "name", None))


@signals.task_postrun.connect
def _clear_task_context(**_: Any) -> None:
    clear_request_context()
    get_logger("worker").debug("task_context_cleared")
