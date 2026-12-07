"""Liveness, readiness and metrics endpoints (not under /api/v1)."""

from __future__ import annotations

import asyncio
import ipaddress
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from autoresearch_core.logging import get_logger

log = get_logger(__name__)
router = APIRouter(tags=["operations"])

CHECK_TIMEOUT_S = 2.0


@dataclass(frozen=True)
class ReadinessCheck:
    """A named dependency check. ``run`` raises (or returns an error message) when not ready."""

    name: str
    run: Callable[[], Awaitable[str | None]]


class CheckResult(BaseModel):
    status: str  # "ok" | "error"
    duration_ms: float
    detail: str | None = None


class Readiness(BaseModel):
    status: str  # "ready" | "not_ready"
    checks: dict[str, CheckResult]


class Liveness(BaseModel):
    status: str
    service: str
    version: str


async def _run_check(check: ReadinessCheck) -> CheckResult:
    start = time.perf_counter()
    try:
        problem = await asyncio.wait_for(check.run(), timeout=CHECK_TIMEOUT_S)
        status, detail = ("error", problem) if problem else ("ok", None)
    except TimeoutError:
        status, detail = "error", f"timed out after {CHECK_TIMEOUT_S:.0f}s"
    except Exception as exc:  # noqa: BLE001  a failing dependency must not crash the probe
        status, detail = "error", type(exc).__name__  # no messages: they can contain hosts or credentials
    return CheckResult(status=status, duration_ms=round((time.perf_counter() - start) * 1000, 1), detail=detail)


@router.get("/healthz", response_model=Liveness, summary="Liveness: the process is up")
async def healthz(request: Request) -> Liveness:
    s = request.app.state.settings
    return Liveness(status="ok", service=s.service_name, version=s.version)


@router.get(
    "/readyz",
    response_model=Readiness,
    summary="Readiness: dependencies reachable, migrations at head",
    responses={503: {"model": Readiness}},
)
async def readyz(request: Request) -> Response:
    checks: list[ReadinessCheck] = request.app.state.readiness_checks
    results = await asyncio.gather(*(_run_check(c) for c in checks))
    by_name = {c.name: r for c, r in zip(checks, results, strict=True)}
    ready = all(r.status == "ok" for r in results)
    if not ready:
        log.warning("not_ready", failing=[n for n, r in by_name.items() if r.status != "ok"])
    body = Readiness(status="ready" if ready else "not_ready", checks=by_name)
    return JSONResponse(body.model_dump(), status_code=200 if ready else 503)


def _is_private(host: str | None) -> bool:
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host in ("localhost", "testclient")
    return ip.is_private or ip.is_loopback


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request) -> Response:
    allow_public = request.app.state.settings.metrics_allow_public
    if not allow_public and not _is_private(request.client.host if request.client else None):
        return Response(status_code=404)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
