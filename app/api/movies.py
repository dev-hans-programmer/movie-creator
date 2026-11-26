"""Register the movie resource and its collection routes."""

from fastapi import FastAPI

from app.api.routes.movies import router


def install_movie_routes(app: FastAPI) -> None:
    app.include_router(router)
