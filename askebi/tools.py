"""The agent's tools. One registry serves the agent loop, the MCP server and the HTTP API.

Every call is recorded on the ToolContext, so the answer validator can check that cited query ids were run, succeeded,
and contain the value the answer states.
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from typing import Callable

from askebi import db
from askebi.retrieval.search import search

TOOL_SPECS: dict[str, dict] = {
    "run_sql": {
        "description": "Run one read-only SQLite SELECT against the NBA stats database and get rows back with a query "
                       "id like [q_1a2b3c4d]. Cite that id as evidence for any number you report. Max 200 rows.",
        "params": {"sql": "One SELECT statement (CTEs allowed)."},
    },
    "search_docs": {
        "description": "Search the knowledge base: table and column docs, stat definitions (true shooting, comeback, "
                       "double-double, on the court together ...) and data coverage limits. Returns sections with ids "
                       "like [kb:glossary#comeback] to cite.",
        "params": {"query": "What you need defined or checked, in plain words."},
    },
    "find_player": {
        "description": "Resolve a player name, nickname or misspelling to player_id candidates (with teams and years). "
                       "Use before filtering player_games by a player.",
        "params": {"name": "The player's name or nickname, one player per call."},
    },
    "find_team": {
        "description": "Resolve a team name, city or nickname to its team code (e.g. 'Dubs' -> GS).",
        "params": {"name": "The team's name, city or nickname."},
    },
}


@dataclass
class ToolCall:
    name: str
    args: dict
    text: str = ""
    error: str | None = None
    elapsed_ms: float = 0.0
    sql_id: str | None = None


@dataclass
class ToolContext:
    conn: sqlite3.Connection
    retrieval: bool = True              # off in the no-retrieval ablation: search/find tools are not offered
    search_mode: str = "hybrid"
    calls: list[ToolCall] = field(default_factory=list)
    sql_results: dict[str, db.SqlResult] = field(default_factory=dict)

    def available(self) -> list[str]:
        return list(TOOL_SPECS) if self.retrieval else ["run_sql"]


def _run_sql(ctx: ToolContext, sql: str = "", **_) -> ToolCall:
    r = db.run_sql(ctx.conn, sql or "")
    ctx.sql_results[r.id] = r
    return ToolCall("run_sql", {"sql": sql}, text=r.to_tool_text(), error=r.error, sql_id=r.id)


def _search_docs(ctx: ToolContext, query: str = "", **_) -> ToolCall:
    hits = search(query or "", kinds=("doc",), k=4, mode=ctx.search_mode)
    text = "\n\n".join(f"[{h.id}] {h.text}" for h in hits) or "no matching sections"
    return ToolCall("search_docs", {"query": query}, text=text)


def _find_player(ctx: ToolContext, name: str = "", **_) -> ToolCall:
    hits = search(name or "", kinds=("player",), k=5, mode=ctx.search_mode)
    text = "\n".join(f"player_id={h.ref} :: {h.text}" for h in hits) or "no player found in this data"
    return ToolCall("find_player", {"name": name}, text=text)


def _find_team(ctx: ToolContext, name: str = "", **_) -> ToolCall:
    hits = search(name or "", kinds=("team",), k=3, mode=ctx.search_mode)
    text = "\n".join(f"team={h.ref} :: {h.text}" for h in hits) or "no team found"
    return ToolCall("find_team", {"name": name}, text=text)


IMPL: dict[str, Callable[..., ToolCall]] = {
    "run_sql": _run_sql, "search_docs": _search_docs, "find_player": _find_player, "find_team": _find_team,
}


def call(ctx: ToolContext, name: str, args: dict) -> ToolCall:
    t0 = time.perf_counter()
    if name not in ctx.available():
        tc = ToolCall(name, args, error=f"unknown or unavailable tool '{name}'",
                      text=f"ERROR: tool '{name}' is not available. Available: {', '.join(ctx.available())}")
    else:
        try:
            tc = IMPL[name](ctx, **(args or {}))
        except Exception as e:  # a tool failure is returned to the model, never raised into the loop
            tc = ToolCall(name, args, error=f"{type(e).__name__}: {e}", text=f"ERROR: {type(e).__name__}: {e}")
    tc.elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    ctx.calls.append(tc)
    return tc
