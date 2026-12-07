"""One-off bootstrap: create the object-storage buckets the platform and MLflow need.

    uv run python -m autoresearch_core.bootstrap

Safe to run repeatedly. Migrations are run separately with Alembic (owner role).
"""

from __future__ import annotations

from autoresearch_core.logging import configure_logging, get_logger
from autoresearch_core.settings import get_settings
from autoresearch_core.storage import ObjectStorage

MLFLOW_BUCKET = "mlflow-artifacts"


def main() -> None:
    s = get_settings()
    configure_logging(service="bootstrap", env=s.env, level=s.log_level, json=s.log_json)
    log = get_logger(__name__)
    storage = ObjectStorage.from_settings(s)
    for bucket in (s.s3_bucket, MLFLOW_BUCKET):
        storage.ensure_bucket(bucket)
        log.info("bucket_ready", bucket=bucket)


if __name__ == "__main__":
    main()
