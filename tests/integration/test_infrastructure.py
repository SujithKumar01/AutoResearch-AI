"""Integration tests against the real Docker services (`make infra-up bootstrap` first).

uv run pytest -m integration
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from autoresearch_api.main import create_app
from autoresearch_core.db import alembic_config, migration_head
from autoresearch_core.settings import Settings, get_settings
from autoresearch_core.storage import KeyOutsideWorkspace, ObjectStorage, workspace_prefix

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def settings() -> Settings:
    return get_settings()


def _libpq(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def test_migrations_upgrade_downgrade_upgrade(settings: Settings) -> None:
    cfg = alembic_config(settings.alembic_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    with psycopg.connect(_libpq(settings.alembic_url)) as conn:
        assert conn.execute("SELECT to_regclass('app.users')").fetchone() == (None,)
    command.upgrade(cfg, "head")
    with psycopg.connect(_libpq(settings.alembic_url)) as conn:
        rev = conn.execute("SELECT version_num FROM app.alembic_version").fetchone()
    assert rev == (migration_head(),)


def test_app_role_is_least_privilege(settings: Settings) -> None:
    with psycopg.connect(_libpq(settings.database_url.get_secret_value()), autocommit=True) as conn:
        uid = conn.execute(
            "INSERT INTO app.users (email, display_name) VALUES (%s, 'T') RETURNING id",
            (f"{uuid.uuid4().hex}@test.local",),
        ).fetchone()
        assert uid is not None and uid[0].version == 7  # uuidv7() server default
        conn.execute("INSERT INTO app.audit_logs (action, outcome) VALUES ('test.integration', 'success')")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE app.audit_logs SET action = 'tampered'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE app.should_fail (id int)")
        conn.execute("DELETE FROM app.users WHERE id = %s", uid)


def test_audit_log_is_append_only_even_for_owner(settings: Settings) -> None:
    with psycopg.connect(_libpq(settings.alembic_url), autocommit=True) as conn:
        conn.execute("INSERT INTO app.audit_logs (action, outcome) VALUES ('test.owner', 'success')")
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute("DELETE FROM app.audit_logs")


def test_object_storage_roundtrip_and_isolation(settings: Settings) -> None:
    storage = ObjectStorage.from_settings(settings)
    storage.check()
    ws = uuid.uuid4()
    key = workspace_prefix(ws) + "integration/hello.csv"
    stored = storage.put(ws, key, io.BytesIO(b"a,b\n1,2\n"), "text/csv")
    assert stored.size_bytes == 8 and len(stored.sha256) == 64
    assert storage.get_bytes(ws, key) == b"a,b\n1,2\n"
    with pytest.raises(KeyOutsideWorkspace):
        storage.get_bytes(uuid.uuid4(), key)
    storage.delete(ws, key)


def test_readyz_green_against_real_services(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        r = client.get("/readyz")
    assert r.status_code == 200, r.text
    assert {k: v["status"] for k, v in r.json()["checks"].items()} == {
        "database": "ok",
        "migrations": "ok",
        "redis": "ok",
        "object_storage": "ok",
    }


@pytest.fixture
def worker() -> Iterator[None]:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "autoresearch_worker.celery_app",
            "worker",
            "-Q",
            "default",
            "--concurrency",
            "1",
            "-n",
            f"itest-{uuid.uuid4().hex[:6]}@%h",
            "--without-gossip",
            "--without-mingle",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "AR_LOG_LEVEL": "WARNING"},
    )
    try:
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def test_worker_round_trip_through_redis(worker: None) -> None:
    from autoresearch_worker.celery_app import celery_app

    deadline = time.time() + 30
    result = celery_app.send_task("system.ping", headers={"request_id": "itest-rid"})
    reply = result.get(timeout=max(1, deadline - time.time()))
    assert reply["pong"] == "ok"
    assert result.status == "SUCCESS"
