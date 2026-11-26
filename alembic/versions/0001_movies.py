"""Create the movie catalog."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_movies"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "movies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("release_date", sa.Date(), nullable=False),
        sa.Column("actors", postgresql.ARRAY(sa.String(255)), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_movies_name_nonblank"),
        sa.CheckConstraint(
            "array_position(actors, NULL) IS NULL", name="ck_movies_actors_no_nulls"
        ),
    )


def downgrade() -> None:
    op.drop_table("movies")
