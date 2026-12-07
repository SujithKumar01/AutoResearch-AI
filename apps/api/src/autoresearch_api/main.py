"""FastAPI application factory.

uv run uvicorn autoresearch_api.main:create_app --factory --reload --port 8100
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from autoresearch_api import health
from autoresearch_api.deps import csrf_protect
from autoresearch_api.errors import install_error_handlers
from autoresearch_api.health import ReadinessCheck
from autoresearch_api.middleware import RequestContextMiddleware
from autoresearch_api.resources import Resources
from autoresearch_api.routers import auth, datasets, meta, projects, workspaces
from autoresearch_core.logging import configure_logging, get_logger
from autoresearch_core.settings import Settings, get_settings

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings | None = None,
    *,
    resources: Resources | None = None,
    readiness_checks: list[ReadinessCheck] | None = None,
) -> FastAPI:
    """Build the app. Tests may pass settings, resources or readiness checks explicitly."""
    s = settings or get_settings()
    configure_logging(service="api", env=s.env, level=s.log_level, json=s.log_json)
    log = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        res = resources or Resources.from_settings(s)
        app.state.resources = res
        app.state.readiness_checks = readiness_checks if readiness_checks is not None else res.readiness_checks()
        log.info("api_started", version=s.version, env=s.env)
        try:
            yield
        finally:
            await res.close()
            log.info("api_stopped")

    docs = s.api_docs_enabled
    app = FastAPI(
        title="AutoResearch AI API",
        version=s.version,
        description="Autonomous, reliability-checked ML experimentation for tabular data.",
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = s
    app.state.readiness_checks = readiness_checks or []

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-CSRF-Token", "Idempotency-Key", "If-Match"],
        expose_headers=["X-Request-ID", "ETag", "Location", "Retry-After"],
    )
    app.add_middleware(RequestContextMiddleware)  # outermost: every response gets a request ID
    install_error_handlers(app)

    app.include_router(health.router)
    # CSRF double-submit check on every state-changing /api/v1 request (docs/SYSTEM_DESIGN.md §6).
    v1 = APIRouter(prefix=API_PREFIX, dependencies=[Depends(csrf_protect)])
    for module in (meta, auth, workspaces, projects, datasets):
        v1.include_router(module.router)
    app.include_router(v1)
    return app


def run() -> None:
    import uvicorn

    uvicorn.run("autoresearch_api.main:create_app", factory=True, host="127.0.0.1", port=8100, proxy_headers=True)
