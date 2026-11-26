# Movie Creator

Movie Creator is a FastAPI service for creating, retrieving, listing, updating, and deleting movies. PostgreSQL stores each movie's name, calendar release date, and ordered list of actor names. Responses include a UUID and creation/update timestamps.

## Run locally

Install `uv` and optionally `make`. The project targets Python 3.13. To start the API and PostgreSQL together, install Docker with Compose and run `make docker-up` (or `docker compose up --build -d`). Compose applies migrations before starting the API. Its sample credentials are for local development only, PostgreSQL is not published on the host, and the API binds to host loopback. Use `make docker-down` to stop it without deleting data.

To run Python directly with an existing PostgreSQL instance:

```sh
uv python install 3.13
cp .env.example .env
# Set MOVIE_CREATOR_DATABASE_URL in .env for your local instance.
make install
make migrate
make dev
```

Open <http://127.0.0.1:8000/docs> for interactive API documentation. Swagger UI, ReDoc, and OpenAPI are disabled in staging and production.

## API

| Method | Path | Result |
| --- | --- | --- |
| POST | `/api/v1/movies` | `201`, movie and `Location` header |
| GET | `/api/v1/movies` | `200`, array of movies in ascending UUID order |
| GET | `/api/v1/movies/{id}` | `200`, movie |
| PATCH | `/api/v1/movies/{id}` | `200`, updated movie |
| DELETE | `/api/v1/movies/{id}` | `204`, empty body |

```sh
curl -i -X POST http://127.0.0.1:8000/api/v1/movies \
  -H 'Content-Type: application/json' \
  -d '{"name":"Arrival","release_date":"2016-11-11","actors":["Amy Adams"]}'
curl -i 'http://127.0.0.1:8000/api/v1/movies?limit=10'
```

Use the returned `Location` for item requests. PATCH changes only supplied fields; for example, `{"actors":[]}` clears the cast. Dates use `YYYY-MM-DD`, and actors are strings, not separate resources. The list limit defaults to 50 and accepts 1–100; when `X-Next-Cursor` is returned, pass that UUID as `after`. Pagination is not a snapshot across requests.

Errors use `{"error":{"code":"RESOURCE_NOT_FOUND","message":"The requested resource was not found","details":{}},"request_id":"example"}`. Business validation returns 400, missing records return 404, invalid request structure returns 422, and unexpected errors return a generic 500. The response's `X-Request-ID` matches the error envelope and structured request event.

## Configuration

| Variable | Purpose |
| --- | --- |
| `MOVIE_CREATOR_ENVIRONMENT` | `development` (default), `testing`, `staging`, or `production` |
| `MOVIE_CREATOR_DATABASE_URL` | `postgresql+asyncpg` DSN; required for CRUD and mandatory at startup in staging/production |
| `MOVIE_CREATOR_TRACE_ENDPOINT` | Optional full OTLP/HTTP traces URL, such as `http://collector:4318/v1/traces` |
| `MOVIE_CREATOR_TEST_DATABASE_URL` | Shell variable enabling PostgreSQL-backed tests against a dedicated migrated database |

Process variables override `.env`. Use a secret manager in deployment. Do not commit a populated `.env` or put credentials in the trace URL.

## Checks and migrations

Run `make check` for Ruff, mypy, and pytest. Run `uv run pre-commit install` to enable the local lint and format checks. To enable database tests, export both database variables pointing to a disposable test database, run `make migrate`, then run `make test`. CI migrates a fresh PostgreSQL service and checks for model/schema drift.

Use `make migration MESSAGE='describe the change'` against a database at the current head, review the generated revision, then run `make migrate`. Release pipelines should run `alembic upgrade head` once with a migration role, not on every API replica. To build the image, run `docker build -t movie-creator .`. This task cannot modify the repository-root `uv.lock`; if it is absent, `uv sync` generates it. For reproducible releases, generate and commit the lock in the dependency workflow before building; CI and the Docker build use locked resolution when the lock is present.

## Operations

- `/livez`: process liveness, independent of PostgreSQL. The image health check uses this endpoint.
- `/readyz`: bounded check that expected movie columns are readable. A missing or unavailable database returns 503. Use it for load-balancer readiness, not process restarts.
- `/metrics`: Prometheus request count, failure count, request duration, and database transaction duration (including pool wait). Scrape each replica independently.
- Request events contain route templates, request IDs, and trace IDs. Collect the structured JSON payload after the Uvicorn log prefix, and alert on `request_failed` and probe failures. Sensitive error messages, SQL parameters, and request bodies are not logged by application handlers. Run PostgreSQL-side query profiling with `pg_stat_statements` if transaction metrics show a regression.
- The API has no in-app identity or role model because none was specified. Do not expose anonymous writes to an untrusted network: use private ingress or require access at a trusted gateway, apply body-size and rate limits there, and keep probes and metrics internal. Terminate TLS at ingress and use a restricted runtime database role. Plan for up to ten database connections per process and allow time for graceful shutdown.

If readiness returns 503 while liveness works, verify the DSN, database network access, migration head, and runtime role permissions. If tracing is missing, check the collector URL, including `/v1/traces`, and confirm collector connectivity. If docs return 404, check the selected environment.

See [architecture notes](docs/architecture.md) for the module map, transaction semantics, and deployment trade-offs.
