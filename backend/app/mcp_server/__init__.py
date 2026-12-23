"""MCP server: Streamable HTTP at /mcp, a thin adapter over `app.services` like the REST routes."""

from app.mcp_server.endpoint import McpEndpoint

__all__ = ["McpEndpoint"]
