"""The agent's connection to our own MCP server.

It goes through the real /mcp endpoint, with a token and every check, but inside the process, so
it needs neither a port nor the network.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.types import ASGIApp

# Placing is left out of what the model sees: only the graph does it, after the user's approval.
HIDDEN_FROM_MODEL = frozenset({"place_order"})
_REFUSAL = re.compile(r"\[(\w+)\] (.+?)(?: Details: .*)?$", re.DOTALL)


@dataclass(frozen=True)
class ToolOutcome:
    text: str  # what the model reads
    data: dict[str, Any]  # empty when the tool refused
    error_code: str | None = None

    @property
    def ok(self) -> bool:
        return self.error_code is None

    @property
    def reason(self) -> str:
        """The refusal without its code, for people."""
        found = _REFUSAL.search(self.text)
        return found[2] if found else "Something went wrong with that step."


class GenieTools:
    def __init__(self, client: Client, specs: list[dict[str, Any]]) -> None:
        self._client = client
        self.specs = specs
        self.names = {spec["name"] for spec in specs}

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        result = await self._client.call_tool(name, arguments)
        text = "\n".join(getattr(block, "text", "") for block in result.content)
        if not result.is_error:
            return ToolOutcome(text, result.structured_content or {})
        found = _REFUSAL.search(text)
        return ToolOutcome(text, {}, found[1] if found else "tool_failed")


@asynccontextmanager
async def connect(app: ASGIApp, token: str) -> AsyncIterator[GenieTools]:
    async with (
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            headers={"Authorization": f"Bearer {token}"},
        ) as http,
        Client(streamable_http_client("http://genie.internal/mcp", http_client=http)) as client,
    ):
        listed = await client.list_tools()
        yield GenieTools(
            client,
            [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                }
                for tool in listed.tools
                if tool.name not in HIDDEN_FROM_MODEL
            ],
        )
