"""The same four tools as an MCP server (stdio), so Claude Code, Claude Desktop or any MCP client can query the data.

    claude mcp add ask-ebi -- uv --directory /path/to/ask-ebi run python -m askebi.mcp_server

Built on the MCP Python SDK 2.x (MCPServer). The read-only guard, row cap and timeout apply exactly as they do for the built-in agent.
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from askebi import db, tools

mcp = MCPServer("ask-ebi", instructions=(
    "NBA regular-season stats 2020-21 to the snapshot date, read-only. Resolve names with find_player / find_team, "
    "look up definitions with search_docs, then query with run_sql and cite the [q_...] ids you used."))
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
_ctx: tools.ToolContext | None = None


def ctx() -> tools.ToolContext:
    global _ctx
    if _ctx is None:
        _ctx = tools.ToolContext(conn=db.connect())
    return _ctx


@mcp.tool(description=tools.TOOL_SPECS["run_sql"]["description"], annotations=READ_ONLY)
def run_sql(sql: str) -> str:
    return tools.call(ctx(), "run_sql", {"sql": sql}).text


@mcp.tool(description=tools.TOOL_SPECS["search_docs"]["description"], annotations=READ_ONLY)
def search_docs(query: str) -> str:
    return tools.call(ctx(), "search_docs", {"query": query}).text


@mcp.tool(description=tools.TOOL_SPECS["find_player"]["description"], annotations=READ_ONLY)
def find_player(name: str) -> str:
    return tools.call(ctx(), "find_player", {"name": name}).text


@mcp.tool(description=tools.TOOL_SPECS["find_team"]["description"], annotations=READ_ONLY)
def find_team(name: str) -> str:
    return tools.call(ctx(), "find_team", {"name": name}).text


if __name__ == "__main__":
    mcp.run()
