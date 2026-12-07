from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autoresearch_api.health import ReadinessCheck
from autoresearch_api.main import create_app
from autoresearch_core.settings import Settings

SETTINGS = Settings(  # type: ignore[call-arg]
    _env_file=None,
    env="test",
    database_url="postgresql+psycopg://u:p@127.0.0.1:1/db",
    redis_url="redis://127.0.0.1:1/0",
    s3_access_key_id="k",
    s3_secret_access_key="s",
    secret_key="t" * 40,
)


async def ok() -> str | None:
    return None


async def broken() -> str | None:
    raise ConnectionError("password=leaked host=10.0.0.5")


def client_with(checks: list[ReadinessCheck]) -> Iterator[TestClient]:
    app = create_app(SETTINGS, readiness_checks=checks)

    @app.get("/api/v1/_test/items/{item_id}")
    async def item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @app.get("/api/v1/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def client() -> Iterator[TestClient]:
    yield from client_with([ReadinessCheck("database", ok), ReadinessCheck("redis", ok)])


def test_healthz(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "autoresearch", "version": "0.1.0"}


def test_request_id_generated_and_echoed(client: TestClient) -> None:
    r = client.get("/healthz")
    assert len(r.headers["x-request-id"]) == 32
    assert client.get("/healthz", headers={"X-Request-ID": "trace-42"}).headers["x-request-id"] == "trace-42"
    assert client.get("/healthz", headers={"X-Request-ID": "bad id\r"}).headers["x-request-id"] != "bad id\r"


def test_readyz_all_ok(client: TestClient) -> None:
    r = client.get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert set(body["checks"]) == {"database", "redis"}


def test_readyz_reports_failing_dependency_without_leaking_details() -> None:
    for c in client_with([ReadinessCheck("database", ok), ReadinessCheck("redis", broken)]):
        r = c.get("/readyz")
        assert r.status_code == 503
        body = r.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["database"]["status"] == "ok"
        assert body["checks"]["redis"] == {
            "status": "error",
            "duration_ms": body["checks"]["redis"]["duration_ms"],
            "detail": "ConnectionError",
        }
        assert "leaked" not in r.text and "10.0.0.5" not in r.text


def test_not_found_is_problem_json(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "rid-404"})
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "not_found"
    assert body["status"] == 404
    assert body["request_id"] == "rid-404"
    assert body["type"].endswith("/not_found")


def test_validation_error_is_problem_json(client: TestClient) -> None:
    r = client.get("/api/v1/_test/items/not-a-number")
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert body["errors"][0]["loc"] == ["path", "item_id"]


def test_unhandled_error_hides_internals(client: TestClient) -> None:
    r = client.get("/api/v1/_test/boom")
    assert r.status_code == 500
    assert r.json()["code"] == "internal_error"
    assert "secret internal detail" not in r.text
    assert r.json()["request_id"]


def test_security_headers(client: TestClient) -> None:
    h = client.get("/api/v1/meta").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in h["content-security-policy"]


def test_meta_and_openapi(client: TestClient) -> None:
    meta = client.get("/api/v1/meta").json()
    assert meta["api_version"] == "v1" and meta["environment"] == "test"
    spec = client.get("/api/v1/openapi.json").json()
    assert {"/healthz", "/readyz", "/api/v1/meta"} <= set(spec["paths"])
    assert "/metrics" not in spec["paths"]


def test_metrics_counts_requests_by_route_template(client: TestClient) -> None:
    client.get("/api/v1/_test/items/7")
    text = client.get("/metrics").text
    assert 'route="/api/v1/_test/items/{item_id}"' in text
    assert 'items/7"' not in text  # raw IDs never become label values


def test_metrics_hidden_from_public_clients() -> None:
    app = create_app(SETTINGS, readiness_checks=[])
    with TestClient(app, client=("8.8.8.8", 5000)) as c:
        assert c.get("/metrics").status_code == 404


def test_cors_only_allows_configured_origin(client: TestClient) -> None:
    pre = {"Access-Control-Request-Method": "GET"}
    good = client.options("/api/v1/meta", headers={**pre, "Origin": "http://localhost:3100"})
    assert good.headers.get("access-control-allow-origin") == "http://localhost:3100"
    bad = client.options("/api/v1/meta", headers={**pre, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_api_never_imports_worker_code() -> None:
    src = Path(__file__).resolve().parents[1] / "src"
    offenders = [p for p in src.rglob("*.py") if "autoresearch_worker" in p.read_text()]
    assert offenders == []


def test_state_changing_requests_need_csrf_token(client: TestClient) -> None:
    r = client.post("/api/v1/auth/login", json={"email": "a@example.org", "password": "x"})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"
    client.cookies.set("ar_csrf", "abc")
    r = client.post(
        "/api/v1/auth/login", json={"email": "a@example.org", "password": "x"}, headers={"X-CSRF-Token": "different"}
    )
    assert r.status_code == 403


def test_protected_routes_need_authentication(client: TestClient) -> None:
    for path in ("/api/v1/auth/me", "/api/v1/workspaces"):
        r = client.get(path)
        assert r.status_code == 401 and r.json()["code"] == "not_authenticated"
