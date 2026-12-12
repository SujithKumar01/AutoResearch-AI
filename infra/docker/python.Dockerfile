# API and worker image (one image, different commands). Multi-stage, non-root, arm64 + amd64.
# Build context: repository root.

FROM ghcr.io/astral-sh/uv:0.10.2 AS uv

FROM python:3.12-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first (cached layer), then the workspace packages.
COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
RUN mkdir -p packages/core/src/autoresearch_core apps/api/src/autoresearch_api apps/worker/src/autoresearch_worker \
 && uv sync --frozen --no-default-groups --all-packages --no-install-workspace
COPY packages/core packages/core
COPY apps/api apps/api
COPY apps/worker apps/worker
RUN uv sync --frozen --no-default-groups --all-packages --no-editable

FROM python:3.12-slim-bookworm AS runtime
ARG GIT_SHA=unknown
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AR_GIT_SHA=$GIT_SHA
# Security updates for the base image's OS packages (the image scan fails on HIGH/CRITICAL with a fix available).
# libgomp: OpenMP runtime needed by XGBoost and LightGBM.
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app packages/core/alembic.ini packages/core/alembic.ini
# The worker reuses the prototype's profiler until it moves into packages/engine (ADR-020).
COPY --chown=app:app autoresearch /app/autoresearch
USER app
EXPOSE 8000
CMD ["uvicorn", "autoresearch_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
