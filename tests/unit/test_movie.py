import pytest

from app.application.movies import MovieService
from app.domain.errors import InvalidInputError
from app.domain.movie import MAX_ACTORS, movie_actors, movie_text


@pytest.mark.parametrize("value", [" ", "a\x00b", "a" * 256])
def test_invalid_movie_text(value: str) -> None:
    with pytest.raises(InvalidInputError):
        movie_text(value)


def test_actors_keep_order_and_duplicates() -> None:
    assert movie_actors((" Z ", "A", "Z")) == ("Z", "A", "Z")
    assert movie_actors(()) == ()
    with pytest.raises(InvalidInputError):
        movie_actors(("Actor",) * (MAX_ACTORS + 1))


@pytest.mark.asyncio
async def test_invalid_list_limit_does_not_open_transaction() -> None:
    def unexpected_transaction() -> None:
        pytest.fail("Invalid input must be rejected before opening a transaction")

    with pytest.raises(InvalidInputError):
        await MovieService(unexpected_transaction).list_movies(limit=0)
