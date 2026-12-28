"""An MCP server, so any MCP app (Claude Desktop, for example) can ask about prices.

  python -m count_on_canada.server
"""
from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

from .data import Prices, QueryError

server = MCPServer("count-on-canada")
prices = Prices()


@server.tool()
def describe_data() -> str:
    """What the price data covers, its columns, and what it cannot tell you. Read this first."""
    return prices.schema()


@server.tool()
def query_prices(sql: str) -> str:
    """Run one read-only SQLite SELECT on the prices table. Returns up to 50 rows as JSON."""
    try:
        return json.dumps(prices.query(sql))
    except QueryError as error:
        return json.dumps({"error": str(error)})


if __name__ == "__main__":
    server.run()
