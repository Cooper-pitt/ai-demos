"""Shared helpers. Database tests need `docker compose up -d --wait` first."""

import asyncio

import psycopg
from mcp import Client

from ask_the_business import database


def connect_as_admin(dbname=database.DATABASE, **options):
    """The superuser connection, for tests that need to set something up."""
    return psycopg.connect(
        host="127.0.0.1",
        port=15434,
        dbname=dbname,
        user="postgres",
        password=database.password("postgres"),
        **options,
    )


def call_tool(server, name, arguments=None):
    """Call a tool through the MCP protocol, in memory."""

    async def call():
        async with Client(server) as client:
            return await client.call_tool(name, arguments or {})

    return asyncio.run(call())
