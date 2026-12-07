"""Shared pytest setup.

Unit tests need no services. When there is no local .env (e.g. in CI), harmless placeholder settings are
provided so modules that read settings at import time (the Celery app) can be imported. Integration tests
(`-m integration`) need the real values from .env or the CI environment.
"""

import os
from pathlib import Path

if not (Path(__file__).parent / ".env").exists():
    for key, value in {
        "AR_ENV": "test",
        "AR_DATABASE_URL": "postgresql+psycopg://app:app@127.0.0.1:5433/autoresearch",
        "AR_REDIS_URL": "redis://127.0.0.1:6380/0",
        "AR_S3_ACCESS_KEY_ID": "test-access-key",
        "AR_S3_SECRET_ACCESS_KEY": "test-secret-key",
        "AR_SECRET_KEY": "unit-tests-only-" + "x" * 32,
        "AR_LOG_JSON": "true",
    }.items():
        os.environ.setdefault(key, value)
