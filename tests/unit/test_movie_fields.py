from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from app.domain.errors import InvalidInputError
from app.domain.movie import MAX_ACTORS, Movie, movie_actors
from app.schemas.movie import Movie as MovieResponse
from app.schemas.movie import MovieCreate, MovieUpdate, movie_changes


@pytest.mark.parametrize(
    "invalid_date",
    [None, 1709164800, "1709164800", "2024-02-29T00:00:00Z", "2023-02-29"],
)
def test_create_and_patch_reject_non_calendar_dates(invalid_date: object) -> None:
    with pytest.raises(ValidationError):
        MovieCreate.model_validate(
            {"name": "Film", "release_date": invalid_date, "actors": []}
        )
    with pytest.raises(ValidationError):
        TypeAdapter(MovieUpdate).validate_python({"release_date": invalid_date})


@pytest.mark.parametrize("invalid_actors", [None, "Actor", [None], [42]])
def test_create_and_patch_reject_invalid_actor_lists(invalid_actors: object) -> None:
    with pytest.raises(ValidationError):
        MovieCreate.model_validate(
            {"name": "Film", "release_date": "2024-02-29", "actors": invalid_actors}
        )
    with pytest.raises(ValidationError):
        TypeAdapter(MovieUpdate).validate_python({"actors": invalid_actors})


def test_patch_distinguishes_omitted_actors_from_empty_list() -> None:
    adapter = TypeAdapter(MovieUpdate)
    assert movie_changes(adapter.validate_python({"release_date": "2024-02-29"})) == {
        "release_date": date(2024, 2, 29)
    }
    assert movie_changes(adapter.validate_python({"actors": []})) == {"actors": ()}


def test_actor_names_preserve_order_and_duplicates_in_read_schemas() -> None:
    released = date(2024, 2, 29)
    timestamp = datetime(2024, 3, 1, tzinfo=UTC)
    actors = movie_actors((" Actor B ", "Actor A", "Actor B"))
    movie = Movie(UUID(int=1), "Film", released, actors, timestamp, timestamp)
    item = MovieResponse.model_validate(movie)
    assert item.model_dump(mode="json")["release_date"] == "2024-02-29"
    assert item.model_dump(mode="json")["actors"] == ["Actor B", "Actor A", "Actor B"]
    collection = TypeAdapter(list[MovieResponse])
    assert collection.dump_python(collection.validate_python([movie]), mode="json") == [
        item.model_dump(mode="json")
    ]


@pytest.mark.parametrize(
    "actors", [(" ",), ("Actor\x00",), ("Actor",) * (MAX_ACTORS + 1)]
)
def test_domain_rejects_invalid_actor_values(actors: tuple[str, ...]) -> None:
    with pytest.raises(InvalidInputError):
        movie_actors(actors)
