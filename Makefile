.PHONY: install dev test lint format typecheck check migrate migration docker-up docker-down

install:
	uv sync

dev:
	uv run uvicorn app.main:create_app --factory --reload --no-access-log --no-proxy-headers

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .

typecheck:
	uv run mypy

check: lint typecheck test

migrate:
	uv run alembic upgrade head

migration:
	@test -n "$(MESSAGE)" || { echo 'Use make migration MESSAGE="describe the change"'; exit 1; }
	uv run alembic revision --autogenerate -m "$(MESSAGE)"

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
