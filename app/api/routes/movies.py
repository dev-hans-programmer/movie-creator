"""Movie CRUD and collection pagination. Singular and plural contracts share this router."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response

from app.api.dependencies.movies import get_movie_service
from app.application.movies import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, MovieService
from app.schemas.movie import (
    ErrorResponse,
    Movie,
    MovieCreate,
    MovieUpdate,
    movie_changes,
)

router = APIRouter(
    prefix="/api/v1/movies",
    tags=["movies"],
    responses={
        400: {"model": ErrorResponse, "description": "Invalid movie input"},
        404: {"model": ErrorResponse, "description": "Movie not found"},
        422: {"model": ErrorResponse, "description": "Request validation failed"},
        500: {"model": ErrorResponse, "description": "Internal error"},
    },
)
Service = Annotated[MovieService, Depends(get_movie_service)]


@router.post(
    "",
    status_code=201,
    responses={
        201: {
            "headers": {
                "Location": {
                    "description": "URI of the created movie",
                    "schema": {"type": "string"},
                }
            }
        }
    },
)
async def create_movie(
    payload: MovieCreate, response: Response, service: Service
) -> Movie:
    movie = await service.create(
        payload.name, payload.release_date, tuple(payload.actors)
    )
    response.headers["Location"] = f"/api/v1/movies/{movie.id}"
    return Movie.model_validate(movie)


@router.get(
    "",
    responses={
        200: {
            "headers": {
                "X-Next-Cursor": {
                    "description": "Pass as `after` for the next page. Omitted on the last page.",
                    "schema": {"type": "string", "format": "uuid"},
                }
            }
        }
    },
)
async def list_movies(
    response: Response,
    service: Service,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    after: Annotated[
        UUID | None, Query(description="Exclusive movie ID cursor")
    ] = None,
) -> list[Movie]:
    """List movies in ascending ID order, using the primary key as a cursor."""
    page = await service.list_movies(limit=limit, after=after)
    if page.next_cursor is not None:
        response.headers["X-Next-Cursor"] = str(page.next_cursor)
    return [Movie.model_validate(movie) for movie in page.items]


@router.get("/{id}")
async def get_movie(id: UUID, service: Service) -> Movie:
    return Movie.model_validate(await service.get(id))


@router.patch("/{id}")
async def update_movie(
    id: UUID, payload: Annotated[MovieUpdate, Body()], service: Service
) -> Movie:
    return Movie.model_validate(await service.update(id, **movie_changes(payload)))


@router.delete("/{id}", status_code=204, response_class=Response)
async def delete_movie(id: UUID, service: Service) -> Response:
    await service.delete(id)
    return Response(status_code=204)
