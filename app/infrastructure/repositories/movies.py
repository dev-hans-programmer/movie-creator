from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Unpack
from uuid import UUID

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.movies import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.domain.movie import Movie, MovieChanges
from app.infrastructure.database.models import MovieRow
from app.infrastructure.database.runtime import Database

MovieRecord = Movie


def _record(row: MovieRow) -> MovieRecord:
    return MovieRecord(
        row.id,
        row.name,
        row.release_date,
        tuple(row.actors),
        row.created_at,
        row.updated_at,
    )


class MovieRepository:
    """Persistence for Movie; Movies is the collection of the same records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, id: UUID, name: str, release_date: date, actors: tuple[str, ...]
    ) -> MovieRecord:
        statement = (
            insert(MovieRow)
            .values(id=id, name=name, release_date=release_date, actors=actors)
            .returning(MovieRow)
        )
        return _record((await self._session.scalars(statement)).one())

    async def get(self, id: UUID) -> MovieRecord | None:
        row = await self._session.get(MovieRow, id)
        return _record(row) if row is not None else None

    async def list(
        self, *, limit: int = DEFAULT_PAGE_SIZE, after: UUID | None = None
    ) -> list[MovieRecord]:
        # Allow one extra row so the service can detect continuation without a count.
        if not 1 <= limit <= MAX_PAGE_SIZE + 1:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE + 1}")
        statement = select(MovieRow).order_by(MovieRow.id).limit(limit)
        if after is not None:
            statement = statement.where(MovieRow.id > after)
        return [_record(row) for row in await self._session.scalars(statement)]

    async def update(
        self, id: UUID, **changes: Unpack[MovieChanges]
    ) -> MovieRecord | None:
        if not changes:
            return await self.get(id)
        statement = (
            update(MovieRow)
            .where(MovieRow.id == id)
            .values(**changes)
            .returning(MovieRow)
            .execution_options(populate_existing=True)
        )
        row = (await self._session.scalars(statement)).one_or_none()
        return _record(row) if row is not None else None

    async def delete(self, id: UUID) -> bool:
        statement = delete(MovieRow).where(MovieRow.id == id).returning(MovieRow.id)
        return (await self._session.scalars(statement)).one_or_none() is not None


@asynccontextmanager
async def movie_transaction(database: Database) -> AsyncIterator[MovieRepository]:
    async with database.transaction() as session:
        yield MovieRepository(session)
