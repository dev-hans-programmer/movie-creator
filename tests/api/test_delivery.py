import json
import logging
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

COLLECTION = "/api/v1/movies"


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    monkeypatch.delenv("MOVIE_CREATOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("MOVIE_CREATOR_TRACE_ENDPOINT", raising=False)
    return create_app(Settings(_env_file=None))


def test_composed_app_without_database(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="uvicorn.error.movie_creator")
    with TestClient(app) as client:
        assert client.get("/livez").status_code == 200
        assert client.get("/readyz").status_code == 503
        assert COLLECTION in client.get("/openapi.json").json()["paths"]
        response = client.get(COLLECTION, headers={"X-Request-ID": "delivery-test"})
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
    events = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "uvicorn.error.movie_creator"
    ]
    failure = next(event for event in events if event["event"] == "request_failed")
    assert failure["request_id"] == "delivery-test"
    assert failure["error_code"] == "DATABASE_ERROR"
    assert len(failure["trace_id"]) == 32


@pytest.fixture
def database_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    url = os.environ.get("MOVIE_CREATOR_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOVIE_CREATOR_TEST_DATABASE_URL to a migrated test database")
    monkeypatch.setenv("MOVIE_CREATOR_DATABASE_URL", url)
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", "testing")
    monkeypatch.delenv("MOVIE_CREATOR_TRACE_ENDPOINT", raising=False)
    with TestClient(create_app(Settings(_env_file=None))) as client:
        yield client


def test_public_crud_and_concurrent_disjoint_patches(
    database_client: TestClient,
) -> None:
    client = database_client
    assert client.get("/readyz").status_code == 200
    created = client.post(
        COLLECTION,
        json={"name": "Arrival", "release_date": "2016-11-11", "actors": ["Amy Adams"]},
    )
    assert created.status_code == 201
    location = created.headers["Location"]
    try:
        movie = created.json()
        assert movie["actors"] == ["Amy Adams"]
        assert movie["release_date"] == "2016-11-11"
        assert client.get(location).json() == movie
        with ThreadPoolExecutor(max_workers=2) as executor:
            name = executor.submit(client.patch, location, json={"name": "New name"})
            cast = executor.submit(client.patch, location, json={"actors": []})
            assert name.result(timeout=20).status_code == 200
            assert cast.result(timeout=20).status_code == 200
        updated = client.get(location).json()
        assert updated["name"] == "New name"
        assert updated["actors"] == []
        assert updated["created_at"] == movie["created_at"]
        page = client.get(COLLECTION)
        assert page.status_code == 200
        assert isinstance(page.json(), list)
        deleted = client.delete(location)
        assert deleted.status_code == 204
        assert deleted.content == b""
        assert client.get(location).status_code == 404
        assert (
            "movie_db_transaction_duration_seconds_count" in client.get("/metrics").text
        )
    finally:
        client.delete(location)
