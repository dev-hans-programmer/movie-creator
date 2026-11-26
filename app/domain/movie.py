from dataclasses import dataclass
from datetime import date, datetime
from typing import TypedDict
from uuid import UUID

from app.domain.errors import InvalidInputError

MAX_TEXT_LENGTH = 255
MAX_ACTORS = 100


def movie_text(value: str) -> str:
    value = value.strip()
    if not value or len(value) > MAX_TEXT_LENGTH or "\x00" in value:
        raise InvalidInputError()
    return value


def movie_actors(values: tuple[str, ...]) -> tuple[str, ...]:
    if len(values) > MAX_ACTORS:
        raise InvalidInputError()
    return tuple(movie_text(value) for value in values)


@dataclass(frozen=True, slots=True)
class Movie:
    id: UUID
    name: str
    release_date: date
    actors: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


class MovieChanges(TypedDict, total=False):
    name: str
    release_date: date
    actors: tuple[str, ...]
