from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.domain.errors import DatabaseError
from app.infrastructure.database.models import MovieRow


class Database:
    def __init__(self, settings: Settings) -> None:
        if settings.database_url is None:
            raise ValueError("Database configuration is required")
        self.engine = create_async_engine(
            str(settings.database_url.get_secret_value()),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=5,
            hide_parameters=True,
            connect_args={"timeout": 5, "command_timeout": 10},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.transaction_count = 0
        self.transaction_seconds = 0.0

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Measure pool wait, database work, and commit or rollback as one unit."""
        started = perf_counter()
        try:
            async with self.sessions.begin() as session:
                yield session
        except SQLAlchemyError as exc:
            raise DatabaseError() from exc
        finally:
            self.transaction_count += 1
            self.transaction_seconds += perf_counter() - started

    async def ping(self) -> None:
        async with self.transaction() as session:
            # Resolve all required columns and check read access without scanning rows.
            await session.execute(select(MovieRow).limit(0))

    async def close(self) -> None:
        await self.engine.dispose()
