"""FastAPI application factory.

`create_app()` is the only place the application is assembled. Tests call it with explicit
settings; `uvicorn app.main:app` uses the module-level instance built from the environment.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

from app import __version__
from app.agent.model import create_models
from app.agent.service import GenieService
from app.api.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.api.routes import routers
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import create_engine, create_session_factory
from app.mcp_server import McpEndpoint
from app.mcp_server.sign_in import sign_in_routes
from app.services.container import Services
from app.services.context import ServiceContext, utc_now

logger = logging.getLogger(__name__)

DESCRIPTION = (
    "Commerce backend for Twiggy Genie: order food from any AI assistant over MCP. "
    "The user, search, cart and order API. Rules are enforced here, never by a language model."
)


def create_app(
    settings: Settings | None = None,
    clock: Callable[[], datetime] = utc_now,
    models: Sequence[BaseChatModel] = (),
) -> FastAPI:
    """`models` replaces the configured language models, for tests."""
    settings = settings or get_settings()
    if settings.jwt_secret is None:  # impossible in production: settings validation requires it
        settings = settings.model_copy(update={"jwt_secret": SecretStr(secrets.token_hex(32))})

    mcp = McpEndpoint(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level, settings.secret_values())
        engine = create_engine(settings)  # lazy: does not connect
        app.state.engine = engine
        context = ServiceContext(create_session_factory(engine), settings, clock)
        app.state.services = Services.build(context)
        app.state.genie = GenieService(
            app, app.state.services, context, models or create_models(settings)
        )
        logger.info(
            "application started",
            extra={
                "app": settings.app_name,
                "version": __version__,
                "environment": settings.app_env,
                "docs_enabled": settings.docs_enabled,
                "genie_available": app.state.genie.available,
            },
        )
        try:
            async with mcp.run():
                yield
        finally:
            await app.state.genie.close()
            await engine.dispose()
            logger.info("application stopped")

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        debug=settings.debug,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings

    register_exception_handlers(app)
    # Middleware order: the last one added is the outermost. CORS must wrap the request
    # context layer so that its error responses also carry CORS headers.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=False,  # bearer tokens travel in headers, not cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "X-Request-ID",
            "Mcp-Protocol-Version",
            "Mcp-Session-Id",
            "Mcp-Method",
            "Mcp-Name",
        ],
        expose_headers=["X-Request-ID", "WWW-Authenticate"],
        max_age=600,
    )

    for router in routers:
        app.include_router(router)
    app.router.routes.extend([*mcp.routes(), *sign_in_routes(settings)])
    return app


def __getattr__(name: str) -> FastAPI:
    """Lazily build the module-level `app` that `uvicorn app.main:app` imports.

    Building at import time would read the environment as a side effect of merely importing
    this module (e.g. during test collection). PEP 562 defers it to first access.
    """
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
