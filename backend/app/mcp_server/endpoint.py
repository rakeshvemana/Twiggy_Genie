"""Serves the tools over HTTP and lets nobody in without a valid bearer token."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.mcpserver import MCPServer
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.core.config import Settings
from app.core.exceptions import AppError, UnauthorizedError, app_error_response
from app.mcp_server.tools import build_server
from app.services.container import Services

MCP_PATH = "/mcp"
RESOURCE_METADATA_PATH = f"/.well-known/oauth-protected-resource{MCP_PATH}"


class McpEndpoint:
    """An ASGI app for one application lifetime.

    It keeps no sessions: every request stands alone, so a restarted or sleeping host never breaks
    a connected assistant. All state is in PostgreSQL.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._external = self._serve(build_server())
        self._genie = self._serve(build_server(for_genie=True))

    def _serve(self, server: MCPServer) -> StreamableHTTPSessionManager:
        server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            # Browsers may call only from our own origins. The Host header is not checked: the
            # public hostname belongs to the hosting platform, and every request needs a token.
            transport_security=TransportSecuritySettings(
                allowed_origins=self._settings.cors_origins, validate_host=False
            ),
        )
        return server.session_manager

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        async with self._external.run(), self._genie.run():
            yield

    def routes(self) -> list[Route]:
        """Both spellings, because some clients do not follow redirects on POST."""
        return [
            Route(path, endpoint=self, include_in_schema=False)
            for path in (MCP_PATH, f"{MCP_PATH}/")
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        services: Services = request.app.state.services
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        try:
            if scheme.lower() != "bearer" or not token:
                raise UnauthorizedError("Send an access token: Authorization: Bearer <token>")
            identity = await services.accounts.authenticate(token.strip())
        except AppError as error:
            refused = app_error_response(error)
            # Tells an assistant without a token where the user can sign in.
            refused.headers["WWW-Authenticate"] = (
                f'Bearer resource_metadata="{self._settings.public_url}{RESOURCE_METADATA_PATH}"'
            )
            await refused(scope, receive, send)
            return
        request.state.identity = identity
        server = self._genie if identity.is_agent else self._external
        await server.handle_request(scope, receive, send)
