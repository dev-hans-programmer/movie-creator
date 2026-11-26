from fastapi import FastAPI

from app.api.movies import install_movie_routes
from app.core.config import Settings
from app.middleware.platform import install_platform, platform_lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Compose the transport and runtime dependencies for one application."""
    config = Settings() if settings is None else settings
    expose_docs = config.environment in {"development", "testing"}
    app = FastAPI(
        title="Movie Creator",
        openapi_url="/openapi.json" if expose_docs else None,
        lifespan=platform_lifespan(config),
    )
    app.state.settings = config
    install_platform(app, config)
    install_movie_routes(app)
    return app
