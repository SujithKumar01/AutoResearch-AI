"""ASGI middleware: request IDs, access logs, HTTP metrics and security headers."""

from __future__ import annotations

import time

from prometheus_client import Counter, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from autoresearch_api.errors import problem
from autoresearch_core.context import REQUEST_ID_HEADER, accept_or_create, request_id_var
from autoresearch_core.logging import bind_context, clear_request_context, get_logger

log = get_logger("http")

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

_SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
_API_CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")
_DOCS_PREFIX = "/api/docs"


def _route_template(scope: Scope) -> str:
    """Low-cardinality route label: '/api/v1/projects/{project_id}', never raw IDs."""
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "unmatched"


class RequestContextMiddleware:
    """Assigns a request ID, binds it to logs, echoes it, records metrics and adds security headers."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = None
        for name, value in scope.get("headers", []):
            if name == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        request_id = accept_or_create(incoming)
        token = request_id_var.set(request_id)
        bind_context(request_id=request_id)
        start = time.perf_counter()
        status = 500
        started = False
        path: str = scope.get("path", "")

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                headers.extend(_SECURITY_HEADERS)
                if not path.startswith(_DOCS_PREFIX):
                    headers.append(_API_CSP)
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            log.error("unhandled_exception", exc_info=exc)
            if started:
                raise
            response = problem(
                500,
                "internal_error",
                "Internal server error",
                "An unexpected error occurred. Quote the request_id when reporting it.",
            )
            await response(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - start
            route = _route_template(scope)
            method = scope.get("method", "")
            if route not in ("/metrics",):
                HTTP_REQUESTS.labels(method, route, str(status)).inc()
                HTTP_LATENCY.labels(method, route).observe(elapsed)
            if route not in ("/healthz", "/metrics"):
                log.info(
                    "http_request", method=method, route=route, status=status, duration_ms=round(elapsed * 1000, 1)
                )
            clear_request_context()
            request_id_var.reset(token)
