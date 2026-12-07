"""Long-lived clients (database, Redis, object storage) and the readiness checks built on them."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autoresearch_api.health import ReadinessCheck
from autoresearch_core.db import current_revision, make_engine, make_sessionmaker, migration_head
from autoresearch_core.settings import Settings
from autoresearch_core.storage import ObjectStorage


@dataclass
class Resources:
    engine: AsyncEngine
    redis: Redis
    storage: ObjectStorage

    @property
    def sessionmaker(self) -> async_sessionmaker[AsyncSession]:
        if not hasattr(self, "_sessionmaker"):
            self._sessionmaker = make_sessionmaker(self.engine)
        return self._sessionmaker

    @classmethod
    def from_settings(cls, s: Settings) -> Resources:
        return cls(
            engine=make_engine(s.database_url.get_secret_value(), pool_size=s.db_pool_size),
            redis=Redis.from_url(s.redis_url.get_secret_value(), socket_connect_timeout=2, socket_timeout=2),
            storage=ObjectStorage.from_settings(s),
        )

    async def close(self) -> None:
        await self.engine.dispose()
        await self.redis.aclose()

    def readiness_checks(self) -> list[ReadinessCheck]:
        head = migration_head()

        async def database() -> str | None:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return None

        async def migrations() -> str | None:
            rev = await current_revision(self.engine)
            if rev != head:
                return f"database at revision {rev or 'none'}, code expects {head}"
            return None

        async def redis() -> str | None:
            await self.redis.ping()
            return None

        async def storage() -> str | None:
            await asyncio.to_thread(self.storage.check)
            return None

        return [
            ReadinessCheck("database", database),
            ReadinessCheck("migrations", migrations),
            ReadinessCheck("redis", redis),
            ReadinessCheck("object_storage", storage),
        ]
