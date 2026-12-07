"""RFC 9457 problem+json error responses (docs/API_DOCUMENTATION.md §2).

Every error has a stable ``code`` and the ``request_id``. 500 responses never include internal details.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from autoresearch_core.context import current_request_id
from autoresearch_core.tenancy import Forbidden, NotFound
from autoresearch_core.text import BadCursor

PROBLEM_JSON = "application/problem+json"
TYPE_BASE = "https://autoresearch.dev/problems/"

_STATUS_CODES = {
    400: ("bad_request", "Bad request"),
    401: ("not_authenticated", "Authentication required"),
    403: ("forbidden", "Forbidden"),
    404: ("not_found", "Not found"),
    405: ("method_not_allowed", "Method not allowed"),
    409: ("conflict", "Conflict"),
    412: ("precondition_failed", "Precondition failed"),
    413: ("payload_too_large", "Payload too large"),
    422: ("validation_error", "Request validation failed"),
    429: ("rate_limited", "Too many requests"),
    503: ("dependency_unavailable", "Service unavailable"),
}


class ApiError(Exception):
    """Raise from services/routers for an expected, client-facing error."""

    def __init__(
        self, status: int, code: str, detail: str, *, title: str | None = None, headers: dict[str, str] | None = None
    ):
        self.status, self.code, self.detail = status, code, detail
        self.title = title or _STATUS_CODES.get(status, (code, code))[1]
        self.headers = headers


def problem(
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    *,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": TYPE_BASE + code,
        "title": title,
        "status": status,
        "code": code,
        "detail": detail,
        "request_id": current_request_id(),
    }
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


async def _api_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return problem(exc.status, exc.code, exc.title, exc.detail, headers=exc.headers)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code, title = _STATUS_CODES.get(exc.status_code, ("http_error", "HTTP error"))
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != title else None
    return problem(exc.status_code, code, title, detail, headers=getattr(exc, "headers", None))


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")} for e in exc.errors()]
    n = len(errors)
    return problem(
        422,
        "validation_error",
        "Request validation failed",
        f"{n} field{'s are' if n != 1 else ' is'} invalid.",
        errors=errors,
    )


async def _not_found(_: Request, __: Exception) -> JSONResponse:
    return problem(404, "not_found", "Not found", "The resource does not exist or you do not have access to it.")


async def _forbidden(_: Request, exc: Exception) -> JSONResponse:
    return problem(403, "forbidden", "Forbidden", str(exc))


async def _bad_cursor(_: Request, __: Exception) -> JSONResponse:
    return problem(400, "bad_request", "Bad request", "The pagination cursor is invalid.")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFound, _not_found)
    app.add_exception_handler(Forbidden, _forbidden)
    app.add_exception_handler(BadCursor, _bad_cursor)
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    # Unexpected exceptions are turned into a problem+json 500 by RequestContextMiddleware, so the
    # response still carries the request ID.
