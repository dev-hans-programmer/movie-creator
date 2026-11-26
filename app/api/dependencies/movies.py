from functools import partial

from fastapi import Request

from app.application.movies import MovieService
from app.domain.errors import DatabaseError
from app.infrastructure.database.runtime import Database
from app.infrastructure.repositories.movies import movie_transaction


async def get_movie_service(request: Request) -> MovieService:
    database: Database | None = getattr(request.app.state, "database", None)
    if database is None:
        raise DatabaseError()
    return MovieService(partial(movie_transaction, database))
