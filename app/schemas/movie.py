import re
from datetime import date, datetime
from typing import Annotated, TypeAlias
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, field_validator

from app.domain.movie import MovieChanges


def parse_calendar_date(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError("Expected a calendar date in YYYY-MM-DD format")


CalendarDate: TypeAlias = Annotated[date, BeforeValidator(parse_calendar_date)]


class MovieCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    release_date: CalendarDate
    actors: list[str]


class MovieUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    release_date: CalendarDate | None = None
    actors: list[str] | None = None

    @field_validator("name", "release_date", "actors", mode="before")
    @classmethod
    def reject_explicit_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Omit the field rather than supplying null")
        return value


def movie_changes(payload: MovieUpdate) -> MovieChanges:
    changes: MovieChanges = {}
    if payload.name is not None:
        changes["name"] = payload.name
    if payload.release_date is not None:
        changes["release_date"] = payload.release_date
    if payload.actors is not None:
        changes["actors"] = tuple(payload.actors)
    return changes


class Movie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    release_date: date
    actors: list[str]
    created_at: datetime
    updated_at: datetime


MoviesCreate = MovieCreate
MoviesUpdate = MovieUpdate
Movies = Movie


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, object]


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str
