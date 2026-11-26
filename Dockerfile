# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.9.11 AS uv
FROM python:3.13-slim-bookworm AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/movie
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock* ./
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ -f uv.lock ]; then uv sync --locked --no-dev; else uv sync --no-dev; fi

FROM python:3.13-slim-bookworm AS runtime
ENV PATH=/srv/movie/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/movie
RUN groupadd --gid 10001 movie && useradd --uid 10001 --gid 10001 --no-create-home movie
COPY --from=dependencies /srv/movie/.venv .venv
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/livez', timeout=2).close()"]
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers", "--timeout-graceful-shutdown", "20"]
