"""Alembic environment. Runs with the *owner* role (``AR_MIGRATION_DATABASE_URL``), never the app role."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool, text

from autoresearch_core import models  # noqa: F401  (registers tables)
from autoresearch_core.db import APP_SCHEMA, Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if not url or url.startswith("postgresql://unused"):
        from autoresearch_core.settings import get_settings

        url = get_settings().alembic_url
    return url


def run_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        version_table_schema=APP_SCHEMA,
        include_schemas=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as conn:
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {APP_SCHEMA}"))
        conn.commit()
        context.configure(
            connection=conn, target_metadata=target_metadata, version_table_schema=APP_SCHEMA, include_schemas=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
