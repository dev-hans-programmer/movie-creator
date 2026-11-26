import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MOVIE_CREATOR_ENVIRONMENT", raising=False)
    monkeypatch.delenv("MOVIE_CREATOR_DATABASE_URL", raising=False)


def test_development_defaults_do_not_require_database() -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.database_url is None


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployment_requires_database(
    environment: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MOVIE_CREATOR_ENVIRONMENT", environment)
    with pytest.raises(ValidationError, match="a database URL is required"):
        Settings(_env_file=None)


def test_database_url_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql+asyncpg://user:test-password@localhost:5432/movies"
    monkeypatch.setenv("MOVIE_CREATOR_DATABASE_URL", url)
    settings = Settings(_env_file=None)
    assert settings.database_url is not None
    assert str(settings.database_url.get_secret_value()) == url
    assert "test-password" not in repr(settings)
    assert "test-password" not in settings.model_dump_json()


def test_sync_database_driver_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOVIE_CREATOR_DATABASE_URL", "postgresql://localhost/movies")
    with pytest.raises(ValidationError, match="must use postgresql\\+asyncpg"):
        Settings(_env_file=None)
