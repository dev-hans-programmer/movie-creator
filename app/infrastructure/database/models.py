from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class MovieRow(Base):
    __tablename__ = "movies"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="ck_movies_name_nonblank"),
        CheckConstraint(
            "array_position(actors, NULL) IS NULL", name="ck_movies_actors_no_nulls"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    release_date: Mapped[date] = mapped_column(Date)
    actors: Mapped[list[str]] = mapped_column(ARRAY(String(255)))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
