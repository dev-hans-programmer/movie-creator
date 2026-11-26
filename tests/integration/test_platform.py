import os
from datetime import date
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.errors import ResourceNotFoundError
from app.infrastructure.database.runtime import Database
from app.infrastructure.repositories.movies import MovieRepository
from app.middleware.platform import install_platform, platform_lifespan


def test_platform_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    monkeypatch.delenv("MOVIE_CREATOR_DATABASE_URL", raising=False)
    settings = Settings(_env_file=None)
    app = FastAPI(lifespan=platform_lifespan(settings))
    install_platform(app, settings)

    @app.get("/missing")
    async def missing() -> None:
        raise ResourceNotFoundError(metadata={"internal": "private"})

    @app.get("/broken")
    async def broken() -> None:
        raise RuntimeError("private information")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/livez").status_code == 200
        assert client.get("/readyz").status_code == 503
        response = client.get("/missing", headers={"X-Request-ID": "integration-1"})
        assert response.status_code == 404
        assert response.headers["X-Request-ID"] == "integration-1"
        assert response.json() == {
            "error": {
                "code": "RESOURCE_NOT_FOUND",
                "message": "The requested resource was not found",
                "details": {},
            },
            "request_id": "integration-1",
        }
        response = client.get("/broken")
        assert response.status_code == 500
        assert "private information" not in response.text
        assert response.headers["X-Request-ID"] == response.json()["request_id"]
        assert "movie_http_requests_total 4" in client.get("/metrics").text


@pytest.mark.asyncio
async def test_repository_transactions(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("MOVIE_CREATOR_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOVIE_CREATOR_TEST_DATABASE_URL to a migrated test database")
    monkeypatch.setenv("MOVIE_CREATOR_DATABASE_URL", url)
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    database = Database(Settings(_env_file=None))
    movie_id = uuid4()
    rolled_back_id = uuid4()
    released = date(2020, 1, 1)
    try:
        with pytest.raises(ValueError, match="rollback probe"):
            async with database.transaction() as session:
                await MovieRepository(session).create(
                    rolled_back_id, "Film", released, ()
                )
                raise ValueError("rollback probe")
        async with database.transaction() as session:
            repository = MovieRepository(session)
            assert await repository.get(rolled_back_id) is None
            created = await repository.create(movie_id, "Film", released, ("Actor",))
            assert created.created_at.tzinfo is not None
        async with database.transaction() as session:
            repository = MovieRepository(session)
            assert await repository.get(movie_id) == created
            changed = await repository.update(movie_id, name="New title")
            assert changed is not None
            assert changed.name == "New title"
            assert changed.actors == ("Actor",)
            assert changed.release_date == released
            assert changed.created_at == created.created_at
            assert changed.updated_at >= created.updated_at
            assert len(await repository.list(limit=1)) == 1
            assert await repository.delete(movie_id)
        async with database.transaction() as session:
            assert await MovieRepository(session).get(movie_id) is None
    finally:
        try:
            async with database.transaction() as session:
                await MovieRepository(session).delete(movie_id)
                await MovieRepository(session).delete(rolled_back_id)
        finally:
            await database.close()
