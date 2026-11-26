import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_openapi_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    monkeypatch.delenv("MOVIE_CREATOR_DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Movie Creator"


def test_production_disables_public_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "production")
    monkeypatch.setenv(
        "MOVIE_CREATOR_DATABASE_URL", "postgresql+asyncpg://localhost/movies"
    )
    with TestClient(create_app()) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
