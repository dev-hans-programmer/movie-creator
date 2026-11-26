import asyncio
from collections.abc import Callable, Mapping

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from opentelemetry import trace

from app.domain.errors import DatabaseError
from app.infrastructure.database.runtime import Database


def health_router(
    error_response: Callable[
        [Request, int, str, str, Mapping[str, str] | None], JSONResponse
    ],
) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get("/livez")
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @router.get("/readyz")
    async def ready(request: Request) -> JSONResponse:
        database: Database | None = getattr(request.app.state, "database", None)
        if database is not None:
            try:
                async with asyncio.timeout(2):
                    await database.ping()
            except (TimeoutError, DatabaseError):
                trace.get_current_span().add_event("database_readiness_failed")
            else:
                return JSONResponse({"status": "ready"})
        return error_response(request, 503, "NOT_READY", "Database is not ready", None)

    return router
