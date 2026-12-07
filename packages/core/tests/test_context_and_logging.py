import json
import uuid

import pytest

from autoresearch_core.context import accept_or_create
from autoresearch_core.logging import bind_context, clear_request_context, configure_logging, get_logger
from autoresearch_core.storage import KeyOutsideWorkspace, ObjectStorage, workspace_prefix


@pytest.mark.parametrize("good", ["abc-123", "A" * 64, "0193b2c4-aaaa-7bbb-8ccc-0123456789ab"])
def test_valid_request_ids_are_kept(good: str) -> None:
    assert accept_or_create(good) == good


@pytest.mark.parametrize("bad", [None, "", "A" * 65, "has space", "x\nInjected: header", "../etc", "é"])
def test_unsafe_request_ids_are_replaced(bad: str | None) -> None:
    rid = accept_or_create(bad)
    assert rid != bad
    assert len(rid) == 32


def test_logs_are_json_with_context_and_redaction(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(service="unit", env="test", level="INFO", json=True)
    bind_context(request_id="req-1")
    get_logger("t").info("something_happened", password="hunter2", rows=3)
    clear_request_context()
    line = capsys.readouterr().out.strip().splitlines()[-1]
    event = json.loads(line)
    assert event["event"] == "something_happened"
    assert event["request_id"] == "req-1"
    assert event["service"] == "unit"
    assert event["password"] == "[redacted]"
    assert "hunter2" not in line


def test_storage_refuses_keys_outside_workspace() -> None:
    ws, other = uuid.uuid4(), uuid.uuid4()
    ObjectStorage._guard(ws, workspace_prefix(ws) + "datasets/a/v1/x")  # allowed
    for key in (workspace_prefix(other) + "x", "x", workspace_prefix(ws) + "../" + str(other)):
        with pytest.raises(KeyOutsideWorkspace):
            ObjectStorage._guard(ws, key)
