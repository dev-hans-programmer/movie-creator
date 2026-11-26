import asyncio
import json
import logging
import re
import traceback
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Summary,
    generate_latest,
)
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.routes.health import health_router
from app.core.config import Settings
from app.domain.errors import AppError, InvalidInputError, ResourceNotFoundError
from app.infrastructure.database.runtime import Database

_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
_LOG = logging.getLogger("uvicorn.error.movie_creator")


def log_event(level: int, environment: str, event: str, **fields: object) -> None:
    context = trace.get_current_span().get_span_context()
    _LOG.log(
        level,
        "%s",
        json.dumps(
            {
                "event": event,
                "timestamp": datetime.now(UTC).isoformat(),
                "level": logging.getLevelName(level),
                "service": "movie-creator",
                "environment": environment,
                "trace_id": f"{context.trace_id:032x}" if context.is_valid else None,
                **fields,
            }
        ),
    )


class RequestTelemetry:
    def __init__(
        self,
        app: ASGIApp,
        *,
        environment: str,
        on_error: Callable[[Request, Exception], JSONResponse],
        requests: Counter,
        errors: Counter,
        duration: Summary,
    ) -> None:
        self.app = app
        self.environment = environment
        self.on_error = on_error
        self.requests = requests
        self.errors = errors
        self.duration = duration

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        supplied = request.headers.get("x-request-id", "")
        request_id = supplied if _REQUEST_ID.fullmatch(supplied) else uuid4().hex
        request.state.request_id = request_id
        provider: TracerProvider | None = getattr(
            request.app.state, "tracer_provider", None
        )
        tracer = trace.get_tracer("movie-creator", tracer_provider=provider)
        parent = TraceContextTextMapPropagator().extract(dict(request.headers))
        started = perf_counter()
        status = 500
        response_started = False

        async def respond(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != b"x-request-id"
                ]
                message["headers"] = [*headers, (b"x-request-id", request_id.encode())]
            await send(message)

        with tracer.start_as_current_span(
            "HTTP request",
            context=parent,
            kind=SpanKind.SERVER,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            failed = False
            try:
                await self.app(scope, receive, respond)
            except Exception as exc:  # noqa: BLE001 - Central HTTP error boundary.
                failed = True
                error = self.on_error(request, exc)
                if response_started:
                    raise RuntimeError("Response interrupted") from None
                await error(scope, receive, respond)
            finally:
                elapsed = perf_counter() - started
                failed = failed or status >= 500
                self.requests.inc()
                self.duration.observe(elapsed)
                if failed:
                    self.errors.inc()
                route = getattr(scope.get("route"), "path", None)
                if route is not None:
                    span.set_attribute("http.route", route)
                    span.update_name(f"{request.method} {route}")
                span.set_attribute("http.response.status_code", status)
                if failed:
                    span.set_status(StatusCode.ERROR)
                if route not in {"/livez", "/readyz", "/metrics"}:
                    log_event(
                        logging.INFO,
                        self.environment,
                        "http_request",
                        request_id=request_id,
                        route=route,
                        status=status,
                        duration_seconds=elapsed,
                    )


def platform_lifespan(
    settings: Settings,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": "movie-creator",
                    "deployment.environment.name": settings.environment,
                }
            ),
            shutdown_on_exit=False,
        )
        app.state.tracer_provider = provider
        database = None
        try:
            if settings.trace_endpoint is not None:
                provider.add_span_processor(
                    BatchSpanProcessor(
                        OTLPSpanExporter(
                            endpoint=str(settings.trace_endpoint), timeout=3
                        )
                    )
                )
            database = Database(settings) if settings.database_url is not None else None
            app.state.database = database
            yield
        finally:
            try:
                if database is not None:
                    await database.close()
            finally:
                await asyncio.to_thread(provider.shutdown)

    return lifespan


def install_platform(app: FastAPI, settings: Settings) -> None:
    registry = CollectorRegistry()
    requests = Counter(
        "movie_http_requests", "Completed HTTP requests", registry=registry
    )
    errors = Counter("movie_http_errors", "Failed HTTP requests", registry=registry)
    duration = Summary(
        "movie_http_request_duration_seconds",
        "HTTP request duration",
        registry=registry,
    )

    def error_response(
        request: Request,
        status: int,
        code: str,
        message: str,
        headers: Mapping[str, str] | None = None,
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or uuid4().hex
        return JSONResponse(
            {
                "error": {"code": code, "message": message, "details": {}},
                "request_id": request_id,
            },
            status_code=status,
            headers={**(headers or {}), "X-Request-ID": request_id},
        )

    def internal_error(request: Request, exc: Exception) -> JSONResponse:
        # Structured error tracking hook; never include exception text or frame locals.
        log_event(
            logging.ERROR,
            settings.environment,
            "request_failed",
            request_id=getattr(request.state, "request_id", None),
            error_code=exc.code if isinstance(exc, AppError) else "INTERNAL_ERROR",
            error_type=type(exc).__name__,
            frames=[
                {"function": frame.name, "line": frame.lineno}
                for frame in traceback.extract_tb(exc.__traceback__)
            ],
        )
        return error_response(
            request, 500, "INTERNAL_ERROR", "An internal error occurred"
        )

    def middleware(inner: ASGIApp) -> RequestTelemetry:
        return RequestTelemetry(
            inner,
            environment=settings.environment,
            on_error=internal_error,
            requests=requests,
            errors=errors,
            duration=duration,
        )

    app.add_middleware(middleware)

    @app.exception_handler(AppError)
    async def application_error(request: Request, exc: AppError) -> JSONResponse:
        if isinstance(exc, ResourceNotFoundError):
            return error_response(request, 404, exc.code, exc.public_message)
        if isinstance(exc, InvalidInputError):
            return error_response(request, 400, exc.code, exc.public_message)
        return internal_error(request, exc)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(request, 422, "VALIDATION_ERROR", "Invalid request")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        message = "Resource not found" if exc.status_code == 404 else "Request failed"
        return error_response(
            request, exc.status_code, f"HTTP_{exc.status_code}", message, exc.headers
        )

    app.include_router(health_router(error_response))

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request) -> Response:
        body = generate_latest(registry)
        database: Database | None = getattr(request.app.state, "database", None)
        if database is not None:
            body += (
                "# TYPE movie_db_transaction_duration_seconds summary\n"
                f"movie_db_transaction_duration_seconds_count {database.transaction_count}\n"
                f"movie_db_transaction_duration_seconds_sum {database.transaction_seconds}\n"
            ).encode()
        return Response(body, headers={"Content-Type": CONTENT_TYPE_LATEST})
