"""Shared helpers. Database tests need `docker compose up -d --wait` first."""

import asyncio

from mcp import Client


def call_tool(server, name, arguments=None):
    """Call a tool through the MCP protocol, in memory."""

    async def call():
        async with Client(server) as client:
            return await client.call_tool(name, arguments or {})

    return asyncio.run(call())
