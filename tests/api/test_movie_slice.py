import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Unpack
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.api.dependencies.movies import get_movie_service
from app.api.movies import install_movie_routes
from app.application.movies import MovieService, MovieStore
from app.core.config import Settings
from app.domain.movie import Movie, MovieChanges
from app.infrastructure.database.runtime import Database
from app.infrastructure.repositories.movies import MovieRepository
from app.middleware.platform import install_platform


class MemoryStore:
    def __init__(self) -> None:
        self.movies: dict[UUID, Movie] = {}

    async def create(
        self, id: UUID, name: str, release_date: date, actors: tuple[str, ...]
    ) -> Movie:
        now = datetime.now(UTC)
        movie = Movie(id, name, release_date, actors, now, now)
        self.movies[id] = movie
        return movie

    async def get(self, id: UUID) -> Movie | None:
        return self.movies.get(id)

    async def list(self, *, limit: int, after: UUID | None) -> list[Movie]:
        ids = sorted(self.movies)
        return [self.movies[id] for id in ids if after is None or id > after][:limit]

    async def delete(self, id: UUID) -> bool:
        return self.movies.pop(id, None) is not None

    async def update(self, id: UUID, **changes: Unpack[MovieChanges]) -> Movie | None:
        old = self.movies.get(id)
        if old is None:
            return None
        movie = Movie(
            id,
            changes.get("name", old.name),
            changes.get("release_date", old.release_date),
            changes.get("actors", old.actors),
            old.created_at,
            datetime.now(UTC),
        )
        self.movies[id] = movie
        return movie


def build_app(settings: Settings) -> FastAPI:
    app = FastAPI()
    install_platform(app, settings)
    install_movie_routes(app)
    return app


@pytest.fixture
def movie_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    monkeypatch.delenv("MOVIE_CREATOR_DATABASE_URL", raising=False)
    app = build_app(Settings(_env_file=None))
    store = MemoryStore()

    @asynccontextmanager
    async def transaction() -> AsyncIterator[MovieStore]:
        yield store

    def service() -> MovieService:
        return MovieService(transaction)

    app.dependency_overrides[get_movie_service] = service
    return app


def test_movie_contract(movie_app: FastAPI) -> None:
    collection = "/api/v1/movies"
    with TestClient(movie_app) as client:
        created = client.post(
            collection,
            json={"name": " Film ", "release_date": "2020-01-02", "actors": ["Actor"]},
        )
        assert created.status_code == 201
        original = created.json()
        assert original["name"] == "Film"
        assert original["release_date"] == "2020-01-02"
        assert original["actors"] == ["Actor"]
        item = created.headers["Location"]
        assert item == f"{collection}/{original['id']}"
        fetched = client.get(item)
        assert fetched.status_code == 200
        assert fetched.json() == original

        changed = client.patch(item, json={"actors": [], "name": "New title"})
        assert changed.status_code == 200
        assert changed.json()["actors"] == []
        assert changed.json()["name"] == "New title"
        assert changed.json()["release_date"] == original["release_date"]
        assert changed.json()["created_at"] == original["created_at"]
        assert client.get(item).json() == changed.json()

        assert client.patch(item, json={}).status_code == 400
        assert client.patch(item, json={"name": "  "}).status_code == 400
        assert client.patch(item, json={"name": None}).status_code == 422
        assert client.patch(item, json={"id": original["id"]}).status_code == 422
        assert client.get(item).json() == changed.json()
        missing = f"{collection}/{uuid4()}"
        assert client.patch(missing, json={"name": "Valid"}).status_code == 404
        error = client.get(missing, headers={"X-Request-ID": "movie-test"})
        assert error.status_code == 404
        assert error.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert error.json()["error"]["details"] == {}
        assert (
            error.json()["request_id"] == error.headers["X-Request-ID"] == "movie-test"
        )
        assert client.get(f"{collection}/invalid").status_code == 422
        paths = client.get("/openapi.json").json()["paths"]
        assert "201" in paths[collection]["post"]["responses"]
        assert "200" in paths[f"{collection}/{{id}}"]["get"]["responses"]
        assert "200" in paths[f"{collection}/{{id}}"]["patch"]["responses"]


def test_list_and_delete_movies(movie_app: FastAPI) -> None:
    collection = "/api/v1/movies"
    with TestClient(movie_app) as client:
        empty = client.get(collection)
        assert empty.status_code == 200
        assert empty.json() == []
        assert "X-Next-Cursor" not in empty.headers

        movies = []
        for name in ("First title", "Second title"):
            created = client.post(
                collection,
                json={"name": name, "release_date": "2020-01-02", "actors": ["Actor"]},
            )
            assert created.status_code == 201
            assert created.json()["name"] == name
            movies.append(created.json())
        first, second = sorted(movies, key=lambda movie: movie["id"])

        page = client.get(collection, params={"limit": 1})
        assert page.status_code == 200
        assert page.json() == [first]
        cursor = page.headers["X-Next-Cursor"]
        assert cursor == first["id"]

        item = f"{collection}/{cursor}"
        deleted = client.delete(item)
        assert deleted.status_code == 204
        assert deleted.content == b""
        assert client.get(item).status_code == 404
        missing = client.delete(item, headers={"X-Request-ID": "delete-test"})
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert missing.json()["request_id"] == "delete-test"

        last = client.get(collection, params={"limit": 1, "after": cursor})
        assert last.status_code == 200
        assert last.json() == [second]
        assert "X-Next-Cursor" not in last.headers
        assert client.get(collection, params={"limit": 101}).status_code == 422
        assert client.get(collection, params={"limit": 0}).status_code == 422
        assert client.get(collection, params={"after": "invalid"}).status_code == 422
        assert client.delete(f"{collection}/invalid").status_code == 422

        paths = client.get("/openapi.json").json()["paths"]
        assert (
            "X-Next-Cursor" in paths[collection]["get"]["responses"]["200"]["headers"]
        )
        delete_responses = paths[f"{collection}/{{id}}"]["delete"]["responses"]
        assert "content" not in delete_responses["204"]


@pytest.mark.asyncio
async def test_movie_http_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("MOVIE_CREATOR_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOVIE_CREATOR_TEST_DATABASE_URL to a migrated test database")
    monkeypatch.setenv("MOVIE_CREATOR_DATABASE_URL", url)
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    settings = Settings(_env_file=None)
    database = Database(settings)
    app = build_app(settings)
    app.state.database = database
    movie_id: UUID | None = None
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/movies",
                json={
                    "name": "Film",
                    "release_date": "2020-01-02",
                    "actors": ["Actor"],
                },
            )
            assert response.status_code == 201
            movie_id = UUID(response.json()["id"])
            item = response.headers["Location"]
            updated = await client.patch(item, json={"release_date": "2021-01-02"})
            assert updated.status_code == 200
            assert updated.json()["release_date"] == "2021-01-02"
            assert updated.json()["actors"] == ["Actor"]
            assert (await client.get(item)).json() == updated.json()

            before_movie = str(UUID(int=movie_id.int - 1))
            listed = await client.get(
                "/api/v1/movies", params={"limit": 1, "after": before_movie}
            )
            assert listed.status_code == 200
            assert listed.json() == [updated.json()]
            deleted = await client.delete(item)
            assert deleted.status_code == 204
            assert deleted.content == b""
            assert (await client.get(item)).status_code == 404
            assert (await client.delete(item)).status_code == 404
    finally:
        try:
            if movie_id is not None:
                async with database.transaction() as session:
                    await MovieRepository(session).delete(movie_id)
        finally:
            await database.close()
