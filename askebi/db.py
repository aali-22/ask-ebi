"""Read-only SQL over the stats snapshot, with defence in depth.

1. The file is opened read-only (`mode=ro`) and `PRAGMA query_only` is on.
2. An authorizer allows only SELECT, reads, functions and recursive CTEs; writes, ATTACH, PRAGMA, DDL and
   transactions are refused by SQLite itself before the statement runs, whatever the text looks like.
3. One statement per call (sqlite3 refuses more), a wall-clock timeout via the progress handler, and a row cap.
"""
from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from askebi import config

ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}


class SqlRefused(Exception):
    """The statement was refused by a guard (not a SQL error in an allowed query)."""


@dataclass
class SqlResult:
    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    truncated: bool = False
    elapsed_ms: float = 0.0
    error: str | None = None
    refused: bool = False

    @property
    def id(self) -> str:
        return "q_" + hashlib.sha1(" ".join(self.sql.split()).encode()).hexdigest()[:8]

    def to_tool_text(self, max_rows: int = 50) -> str:
        """Compact text the model reads: a header, rows, and a note when cut."""
        if self.error:
            kind = "REFUSED" if self.refused else "ERROR"
            return f"[{self.id}] {kind}: {self.error}"
        lines = [f"[{self.id}] {len(self.rows)} row(s){' (truncated at the row limit)' if self.truncated else ''}",
                 " | ".join(self.columns)]
        for r in self.rows[:max_rows]:
            lines.append(" | ".join("NULL" if v is None else (f"{v:.4g}" if isinstance(v, float) else str(v)) for v in r))
        if len(self.rows) > max_rows:
            lines.append(f"... {len(self.rows) - max_rows} more row(s) not shown")
        return "\n".join(lines)


def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in DENIED_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or config.STATS_DB
    if not p.exists():
        raise FileNotFoundError(f"{p} not found: run `uv run python -m askebi.data.build` first")
    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    conn.set_authorizer(_authorizer)
    return conn


def run_sql(conn: sqlite3.Connection, sql: str, limit: int | None = None, timeout_s: float | None = None) -> SqlResult:
    limit = limit or config.SQL_ROW_LIMIT
    timeout_s = timeout_s or config.SQL_TIMEOUT_S
    res = SqlResult(sql=sql.strip().rstrip(";").strip())
    if not res.sql:
        res.error, res.refused = "empty statement", True
        return res
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    t0 = time.perf_counter()
    try:
        cur = conn.execute(res.sql)
        if cur.description is None:
            raise SqlRefused("only SELECT queries are allowed")
        res.columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(limit + 1)
        res.truncated = len(rows) > limit
        res.rows = [list(r) for r in rows[:limit]]
    except sqlite3.DatabaseError as e:
        msg = str(e)
        if "not authorized" in msg or "prohibited" in msg or "readonly" in msg.lower() or "one statement" in msg:
            res.error, res.refused = f"refused by the read-only guard ({msg})", True
        elif "interrupted" in msg:
            res.error = f"query took longer than {timeout_s:g}s and was stopped; narrow it (filter by season, team or player)"
        else:
            res.error = msg
    except (sqlite3.Warning, sqlite3.ProgrammingError) as e:  # e.g. more than one statement
        res.error, res.refused = f"refused: {e}", True
    except SqlRefused as e:
        res.error, res.refused = str(e), True
    finally:
        conn.set_progress_handler(None, 0)
    res.elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    return res
