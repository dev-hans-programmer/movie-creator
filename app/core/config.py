from typing import Literal, Self

from pydantic import HttpUrl, PostgresDsn, Secret, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MOVIE_CREATOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        frozen=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    environment: Literal["development", "testing", "staging", "production"] = (
        "development"
    )
    database_url: Secret[PostgresDsn] | None = None
    trace_endpoint: HttpUrl | None = None

    @model_validator(mode="after")
    def validate_database_configuration(self) -> Self:
        if self.database_url is None:
            if self.environment in {"staging", "production"}:
                raise ValueError("a database URL is required in staging and production")
        elif self.database_url.get_secret_value().scheme != "postgresql+asyncpg":
            raise ValueError("the database URL must use postgresql+asyncpg")
        if self.trace_endpoint is not None and (
            self.trace_endpoint.username is not None
            or self.trace_endpoint.password is not None
            or self.trace_endpoint.query is not None
            or self.trace_endpoint.fragment is not None
        ):
            raise ValueError(
                "the trace endpoint must not contain credentials or a query"
            )
        return self
