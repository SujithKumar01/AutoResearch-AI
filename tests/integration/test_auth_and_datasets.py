"""Phase 2 integration tests: real PostgreSQL, Redis, S3 and Celery (`make infra-up bootstrap` first).

Covers auth flows, CSRF, RBAC, tenant isolation on every route, uploads (limits and abuse) and profiling.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from autoresearch_api.main import create_app
from autoresearch_core.settings import Settings, get_settings
from autoresearch_worker.tasks import validate_profile

pytestmark = pytest.mark.integration
PASSWORD = "purple-tractor-wednesday"


@pytest.fixture(scope="module")
def settings() -> Settings:
    # Generous limits so the suite itself is not rate limited; one test below lowers them on purpose.
    return get_settings().model_copy(
        update={
            "rate_login_per_minute": 10_000,
            "rate_register_per_minute": 10_000,
            "rate_upload_per_hour": 10_000,
            "upload_max_bytes": 2 * 1024 * 1024,
            "cookie_secure": False,
        }
    )


_OPEN: list[TestClient] = []


@pytest.fixture(autouse=True)
def _close_clients() -> Iterator[None]:
    yield
    while _OPEN:
        _OPEN.pop().__exit__(None, None, None)


class Api:
    """A browser-like client: keeps cookies and sends the CSRF header on unsafe requests."""

    def __init__(self, client: TestClient):
        client.__enter__()  # runs the app lifespan (database, Redis, storage clients)
        _OPEN.append(client)
        self.c = client
        self.c.get("/api/v1/auth/csrf")

    def _h(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        return {"X-CSRF-Token": self.c.cookies.get("ar_csrf") or "", **(extra or {})}

    def get(self, path: str, **kw: Any) -> Any:
        return self.c.get(path, **kw)

    def post(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.c.post(path, json=json, headers=self._h(kw.pop("headers", None)), **kw)

    def patch(self, path: str, json: Any = None) -> Any:
        return self.c.patch(path, json=json, headers=self._h())

    def delete(self, path: str) -> Any:
        return self.c.delete(path, headers=self._h())

    def upload(
        self, path: str, content: bytes, filename: str = "data.csv", ctype: str = "text/csv", **headers: str
    ) -> Any:
        return self.c.post(
            path, content=content, headers=self._h({"Content-Type": ctype, "X-Filename": filename, **headers})
        )


@pytest.fixture
def make_user(settings: Settings) -> Iterator[Any]:
    def _make(name: str = "Tester") -> tuple[Api, dict[str, Any]]:
        api = Api(TestClient(create_app(settings)))
        r = api.post(
            "/api/v1/auth/register",
            {"email": f"{uuid.uuid4().hex[:10]}@example.org", "password": PASSWORD, "display_name": name},
        )
        assert r.status_code == 201, r.text
        return api, r.json()

    yield _make


def csv_bytes(n: int = 60) -> bytes:
    rows = ["id,age,income,city,bought"] + [
        f"{i},{20 + i % 40},{1000 + 37 * i},{['A', 'B', 'C'][i % 3]},{i % 2}" for i in range(n)
    ]
    return ("\n".join(rows) + "\n").encode()


def new_project(api: Api, ws: str, name: str = "Churn study") -> dict[str, Any]:
    r = api.post(f"/api/v1/workspaces/{ws}/projects", {"name": name})
    assert r.status_code == 201, r.text
    return dict(r.json())


# ------------------------------------------------------------------------------------------ auth


def test_register_login_refresh_logout(make_user: Any, settings: Settings) -> None:
    api, me = make_user("Alice")
    assert me["workspaces"][0]["role"] == "owner"
    cookies = {c.name: c for c in api.c.cookies.jar}
    assert {"ar_access", "ar_refresh", "ar_csrf"} <= set(cookies)
    assert api.get("/api/v1/auth/me").json()["user"]["display_name"] == "Alice"

    old_refresh = api.c.cookies.get("ar_refresh")
    assert api.post("/api/v1/auth/refresh").status_code == 204
    assert api.c.cookies.get("ar_refresh") != old_refresh  # rotated

    assert api.post("/api/v1/auth/logout").status_code == 204
    assert api.get("/api/v1/auth/me").status_code == 401

    fresh = Api(TestClient(create_app(settings)))
    r = fresh.post("/api/v1/auth/login", {"email": me["user"]["email"], "password": PASSWORD})
    assert r.status_code == 200 and fresh.get("/api/v1/auth/me").status_code == 200


def test_refresh_token_reuse_revokes_the_family(make_user: Any) -> None:
    api, _ = make_user()
    stolen = api.c.cookies.get("ar_refresh")
    assert api.post("/api/v1/auth/refresh").status_code == 204  # legitimate rotation
    api.c.cookies.set("ar_refresh", stolen, path="/api/v1/auth")  # attacker replays the old token
    r = api.post("/api/v1/auth/refresh")
    assert r.status_code == 401 and r.json()["code"] == "session_revoked"
    assert api.get("/api/v1/auth/me").status_code == 401  # the current access token's session is revoked too


def test_login_errors_do_not_reveal_accounts_and_lockout(make_user: Any, settings: Settings) -> None:
    _, me = make_user()
    anon = Api(TestClient(create_app(settings)))
    unknown = anon.post("/api/v1/auth/login", {"email": "nobody-here@example.org", "password": PASSWORD})
    wrong = anon.post("/api/v1/auth/login", {"email": me["user"]["email"], "password": "not-the-password!"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]
    for _ in range(settings.login_lockout_threshold - 1):
        anon.post("/api/v1/auth/login", {"email": me["user"]["email"], "password": "not-the-password!"})
    locked = anon.post("/api/v1/auth/login", {"email": me["user"]["email"], "password": PASSWORD})
    assert locked.status_code == 429 and locked.json()["code"] == "account_locked"
    assert int(locked.headers["retry-after"]) > 0


def test_weak_password_and_duplicate_email(make_user: Any, settings: Settings) -> None:
    _, me = make_user()
    anon = Api(TestClient(create_app(settings)))
    weak = anon.post("/api/v1/auth/register", {"email": "w@example.org", "password": "short", "display_name": "W"})
    assert weak.status_code == 422 and weak.json()["code"] == "weak_password"
    dup = anon.post(
        "/api/v1/auth/register", {"email": me["user"]["email"].upper(), "password": PASSWORD, "display_name": "Dup"}
    )
    assert dup.status_code == 409


def test_login_rate_limit(settings: Settings) -> None:
    strict = settings.model_copy(update={"rate_login_per_minute": 3})
    ip = f"10.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"  # own counter
    anon = Api(TestClient(create_app(strict), client=(ip, 50000)))
    email = f"rl-{uuid.uuid4().hex[:8]}@example.org"
    codes = [anon.post("/api/v1/auth/login", {"email": email, "password": "x" * 12}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3] == 429


def test_password_change_signs_out_other_sessions(make_user: Any, settings: Settings) -> None:
    api, me = make_user()
    other = Api(TestClient(create_app(settings)))
    other.post("/api/v1/auth/login", {"email": me["user"]["email"], "password": PASSWORD})
    assert other.get("/api/v1/auth/me").status_code == 200
    r = api.post("/api/v1/users/me/password", {"current_password": PASSWORD, "new_password": "new-orange-bicycle-77"})
    assert r.status_code == 204
    assert api.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401


# ------------------------------------------------------------------------------------------ projects + RBAC


def test_projects_crud_and_cursor_pagination(make_user: Any) -> None:
    api, me = make_user()
    ws = me["workspaces"][0]["id"]
    for i in range(5):
        new_project(api, ws, f"P{i}")
    assert api.post(f"/api/v1/workspaces/{ws}/projects", {"name": "P1"}).status_code == 409
    page1 = api.get(f"/api/v1/workspaces/{ws}/projects?limit=2").json()
    page2 = api.get(f"/api/v1/workspaces/{ws}/projects?limit=2&cursor={page1['next_cursor']}").json()
    page3 = api.get(f"/api/v1/workspaces/{ws}/projects?limit=2&cursor={page2['next_cursor']}").json()
    names = [p["name"] for p in page1["items"] + page2["items"] + page3["items"]]
    assert names == ["P4", "P3", "P2", "P1", "P0"] and page3["next_cursor"] is None
    pid = page1["items"][0]["id"]
    assert api.patch(f"/api/v1/projects/{pid}", {"description": "updated"}).json()["description"] == "updated"
    assert api.patch(f"/api/v1/projects/{pid}", {"unknown": 1}).status_code == 422  # extra fields rejected
    assert api.delete(f"/api/v1/projects/{pid}").status_code == 204
    assert api.get(f"/api/v1/projects/{pid}").status_code == 404
    assert api.get(f"/api/v1/workspaces/{ws}/projects?cursor=garbage").status_code == 400


def test_roles_are_enforced_and_owner_kept(make_user: Any) -> None:
    owner, me = make_user("Owner")
    viewer, vme = make_user("Viewer")
    ws = me["workspaces"][0]["id"]
    r = owner.post(f"/api/v1/workspaces/{ws}/members", {"email": vme["user"]["email"], "role": "viewer"})
    assert r.status_code == 201
    pid = new_project(owner, ws)["id"]
    assert viewer.get(f"/api/v1/projects/{pid}").status_code == 200  # can read
    assert viewer.post(f"/api/v1/workspaces/{ws}/projects", {"name": "nope"}).status_code == 403
    assert viewer.upload(f"/api/v1/projects/{pid}/datasets?name=x", csv_bytes()).status_code == 403
    assert viewer.get(f"/api/v1/workspaces/{ws}/audit-logs").status_code == 403
    assert viewer.post(f"/api/v1/workspaces/{ws}/members", {"email": "x@example.org"}).status_code == 403
    # The last owner cannot demote or remove themselves.
    me_id = me["user"]["id"]
    r = owner.patch(f"/api/v1/workspaces/{ws}/members/{me_id}", {"role": "admin"})
    assert r.status_code == 409 and r.json()["code"] == "last_owner"
    assert owner.delete(f"/api/v1/workspaces/{ws}/members/{me_id}").status_code == 409
    logs = owner.get(f"/api/v1/workspaces/{ws}/audit-logs").json()["items"]
    assert {"member.add", "project.create"} <= {e["action"] for e in logs}


# ------------------------------------------------------------------------------------------ datasets


def test_upload_profile_preview_download_and_versions(make_user: Any) -> None:
    api, me = make_user()
    ws = me["workspaces"][0]["id"]
    pid = new_project(api, ws)["id"]
    data = csv_bytes()
    r = api.upload(f"/api/v1/projects/{pid}/datasets?name=Customers", data, filename="../../etc/cust%C3%B8mers.csv")
    assert r.status_code == 202, r.text
    body = r.json()
    v = body["version"]
    assert v["status"] == "validating" and v["version"] == 1 and v["size_bytes"] == len(data)
    assert v["original_filename"] == "custømers.csv"  # path removed, Unicode kept
    assert "storage_key" not in r.text and "ws/" not in r.text  # internal paths never exposed

    assert api.get(f"/api/v1/dataset-versions/{v['id']}/profile").status_code == 409  # not ready yet
    assert validate_profile.run(v["id"])["status"] == "ready"
    assert validate_profile.run(v["id"])["status"] == "ready"  # idempotent on redelivery

    prof = api.get(f"/api/v1/dataset-versions/{v['id']}/profile").json()
    assert 0 < prof["quality_score"] <= 100 and prof["quality_breakdown"]
    kinds = {c["column"]: c["kind"] for c in prof["profile"]["columns"]}
    assert kinds["id"] == "id" and kinds["bought"] == "categorical"
    prev = api.get(f"/api/v1/dataset-versions/{v['id']}/preview?limit=5").json()
    assert prev["columns"][0] == "id" and len(prev["rows"]) == 5 and prev["total_rows"] == 60

    dl = api.get(f"/api/v1/dataset-versions/{v['id']}/download")
    assert dl.status_code == 200 and dl.content == data  # the original, byte for byte
    assert "attachment" in dl.headers["content-disposition"]

    r2 = api.upload(f"/api/v1/datasets/{body['dataset']['id']}/versions", csv_bytes(80))
    assert r2.status_code == 202 and r2.json()["version"]["version"] == 2
    versions = api.get(f"/api/v1/datasets/{body['dataset']['id']}/versions").json()
    assert [x["version"] for x in versions] == [2, 1]
    assert api.upload(f"/api/v1/projects/{pid}/datasets?name=Customers", data).status_code == 409  # name taken


def test_rejected_dataset_reports_reason(make_user: Any) -> None:
    api, me = make_user()
    pid = new_project(api, me["workspaces"][0]["id"])["id"]
    r = api.upload(f"/api/v1/projects/{pid}/datasets?name=Broken", b"a,b\n1,2\n3,4,5,6\n")
    vid = r.json()["version"]["id"]
    assert validate_profile.run(vid)["status"] == "rejected"
    v = api.get(f"/api/v1/dataset-versions/{vid}").json()
    assert v["status"] == "rejected" and v["rejection"]["code"] == "csv_parse_error"


@pytest.mark.parametrize(
    ("content", "filename", "ctype", "status", "code"),
    [
        (b"PK\x03\x04" + b"x" * 100, "data.csv", "text/csv", 400, "unsupported_file_type"),  # zip/xlsx renamed
        (b"\x7fELF" + b"\x00" * 100, "data.csv", "text/csv", 400, "unsupported_file_type"),  # executable
        (csv_bytes(), "data.exe", "text/csv", 400, "unsupported_file_type"),
        (csv_bytes(), "data.csv", "application/x-msdownload", 400, "unsupported_file_type"),
        (b"", "data.csv", "text/csv", 400, "empty_file"),
        (b"a,b\n" + b"1,2\n" * 700_000, "big.csv", "text/csv", 413, "payload_too_large"),  # over the 2 MB test limit
    ],
)
def test_upload_abuse_is_rejected(
    make_user: Any, content: bytes, filename: str, ctype: str, status: int, code: str
) -> None:
    api, me = make_user()
    pid = new_project(api, me["workspaces"][0]["id"])["id"]
    r = api.upload(f"/api/v1/projects/{pid}/datasets?name=x", content, filename=filename, ctype=ctype)
    assert r.status_code == status and r.json()["code"] == code


def test_upload_is_idempotent(make_user: Any) -> None:
    api, me = make_user()
    pid = new_project(api, me["workspaces"][0]["id"])["id"]
    key = str(uuid.uuid4())
    a = api.upload(f"/api/v1/projects/{pid}/datasets?name=Idem", csv_bytes(), **{"Idempotency-Key": key})
    b = api.upload(f"/api/v1/projects/{pid}/datasets?name=Idem", csv_bytes(), **{"Idempotency-Key": key})
    assert a.status_code == b.status_code == 202 and a.json()["version"]["id"] == b.json()["version"]["id"]
    c = api.upload(f"/api/v1/projects/{pid}/datasets?name=Idem", csv_bytes(70), **{"Idempotency-Key": key})
    assert c.status_code == 409 and c.json()["code"] == "idempotency_conflict"


# ------------------------------------------------------------------------------------------ tenant isolation


def test_no_route_leaks_another_workspace(make_user: Any, settings: Settings) -> None:
    """Generated from the OpenAPI document: every route with an ID, called by an outsider, must not succeed."""
    victim, vme = make_user("Victim")
    ws = vme["workspaces"][0]["id"]
    pid = new_project(victim, ws)["id"]
    up = victim.upload(f"/api/v1/projects/{pid}/datasets?name=Secret", csv_bytes()).json()
    validate_profile.run(up["version"]["id"])
    ids = {
        "workspace_id": ws,
        "project_id": pid,
        "dataset_id": up["dataset"]["id"],
        "version_id": up["version"]["id"],
        "user_id": vme["user"]["id"],
    }

    attacker, _ = make_user("Attacker")
    spec = create_app(settings, readiness_checks=[]).openapi()
    checked = 0
    for path, ops in spec["paths"].items():
        params = re.findall(r"{(\w+)}", path)
        if not params:
            continue
        url = path.format(**ids)
        for method in ops:
            if method == "get":
                r = attacker.get(url)
            elif method == "delete":
                r = attacker.delete(url)
            elif method == "patch":
                r = attacker.patch(url, {"role": "owner"} if "/members/" in url else {"name": "pwned"})
            elif url.endswith(("/datasets", "/versions")):
                r = attacker.upload(url + ("?name=x" if url.endswith("/datasets") else ""), csv_bytes())
            else:  # a *valid* body, so the access check itself is what answers
                r = attacker.post(url, {"email": "a@example.org"} if url.endswith("/members") else {"name": "x"})
            assert r.status_code == 404, f"{method.upper()} {path} -> {r.status_code} {r.text[:200]}"
            checked += 1
    assert checked >= 20
    # And nothing was changed for the victim.
    assert victim.get(f"/api/v1/projects/{pid}").json()["name"] == "Churn study"


def test_database_refuses_cross_tenant_links(settings: Settings) -> None:
    """Defence in depth: even raw SQL cannot attach a dataset to another workspace's project."""
    eng = create_engine(settings.database_url.get_secret_value())
    with eng.connect() as conn:
        ws_ids = conn.execute(text("SELECT id FROM app.workspaces LIMIT 2")).scalars().all()
        project = conn.execute(text("SELECT id, workspace_id, created_by FROM app.projects LIMIT 1")).one()
        other = next(w for w in ws_ids if w != project.workspace_id)
        with pytest.raises(Exception, match="fk_datasets_project_tenant"):
            conn.execute(
                text("INSERT INTO app.datasets (workspace_id, project_id, name, created_by) VALUES (:w, :p, 'x', :u)"),
                {"w": other, "p": project.id, "u": project.created_by},
            )


# ------------------------------------------------------------------------------------------ worker path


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
        env={**os.environ, "AR_LOG_LEVEL": "WARNING", "PYTHONPATH": os.getcwd()},
    )
    try:
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def test_upload_is_profiled_by_a_real_worker(make_user: Any, worker: None) -> None:
    api, me = make_user()
    pid = new_project(api, me["workspaces"][0]["id"])["id"]
    vid = api.upload(f"/api/v1/projects/{pid}/datasets?name=Live", csv_bytes()).json()["version"]["id"]
    deadline, status = time.time() + 60, "validating"
    while time.time() < deadline and status == "validating":
        time.sleep(0.5)
        status = api.get(f"/api/v1/dataset-versions/{vid}").json()["status"]
    assert status == "ready"
