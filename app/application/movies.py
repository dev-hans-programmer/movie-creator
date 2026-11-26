from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date
from typing import Protocol, Unpack
from uuid import UUID, uuid4

from app.domain.errors import InvalidInputError, ResourceNotFoundError
from app.domain.movie import Movie, MovieChanges, movie_actors, movie_text

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class MoviePage:
    items: tuple[Movie, ...]
    next_cursor: UUID | None


class MovieStore(Protocol):
    async def create(
        self, id: UUID, name: str, release_date: date, actors: tuple[str, ...]
    ) -> Movie: ...

    async def get(self, id: UUID) -> Movie | None: ...

    async def list(self, *, limit: int, after: UUID | None) -> list[Movie]: ...

    async def update(
        self, id: UUID, **changes: Unpack[MovieChanges]
    ) -> Movie | None: ...

    async def delete(self, id: UUID) -> bool: ...


type MovieTransaction = Callable[[], AbstractAsyncContextManager[MovieStore]]


def movie_not_found(movie_id: UUID) -> ResourceNotFoundError:
    return ResourceNotFoundError(metadata={"movie_id": str(movie_id)})


def require_movie(movie: Movie | None, movie_id: UUID) -> Movie:
    if movie is None:
        raise movie_not_found(movie_id)
    return movie


class MovieService:
    def __init__(self, transaction: MovieTransaction) -> None:
        self._transaction = transaction

    async def create(
        self, name: str, release_date: date, actors: tuple[str, ...]
    ) -> Movie:
        name = movie_text(name)
        actors = movie_actors(actors)
        async with self._transaction() as store:
            return await store.create(uuid4(), name, release_date, actors)

    async def get(self, movie_id: UUID) -> Movie:
        async with self._transaction() as store:
            return require_movie(await store.get(movie_id), movie_id)

    async def list_movies(
        self, *, limit: int = DEFAULT_PAGE_SIZE, after: UUID | None = None
    ) -> MoviePage:
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise InvalidInputError()
        async with self._transaction() as store:
            rows = await store.list(limit=limit + 1, after=after)
        items = tuple(rows[:limit])
        next_cursor = items[-1].id if len(rows) > limit else None
        return MoviePage(items=items, next_cursor=next_cursor)

    async def update(self, movie_id: UUID, **changes: Unpack[MovieChanges]) -> Movie:
        if not changes:
            raise InvalidInputError()
        if "name" in changes:
            changes["name"] = movie_text(changes["name"])
        if "actors" in changes:
            changes["actors"] = movie_actors(changes["actors"])
        async with self._transaction() as store:
            return require_movie(await store.update(movie_id, **changes), movie_id)

    async def delete(self, movie_id: UUID) -> None:
        async with self._transaction() as store:
            if not await store.delete(movie_id):
                raise movie_not_found(movie_id)
