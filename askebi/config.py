"""Paths and settings. Everything can be overridden with an ASKEBI_* environment variable."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _path(var: str, default: Path) -> Path:
    return Path(os.environ.get(var, str(default))).expanduser()


# The source export (ESPN game summaries from the EBI data pipeline). Only the build step reads it.
SOURCE_DB = _path("ASKEBI_SOURCE_DB", ROOT / "data" / "source" / "history.db")
DATA_DIR = _path("ASKEBI_DATA", ROOT / "data")
STATS_DB = DATA_DIR / "askebi.db"          # the frozen, read-only stats snapshot the agent queries
INDEX_DB = DATA_DIR / "index.db"           # retrieval index (FTS5 + vectors)
CACHE_DIR = DATA_DIR / "cache"             # player-name backfill cache, embedding model cache
KB_DIR = ROOT / "askebi" / "kb"            # knowledge base: schema docs, glossary, methodology, findings
RUNS_DIR = _path("ASKEBI_RUNS", ROOT / "runs")

# Games on or before this date (US Eastern) are in the snapshot. Gold answers are computed against it.
SNAPSHOT_DATE = os.environ.get("ASKEBI_SNAPSHOT_DATE", "2026-11-30")

# The model. Claude Opus 5.5 by default; the eval can sweep others.
MODEL = os.environ.get("ASKEBI_MODEL", "claude-opus-5-5")
# Backends tried in order. "claude" and "claude-b" are local Claude Code logins (no API billing);
# "anthropic" is the Messages API (needs ANTHROPIC_API_KEY or an `ant auth login` profile).
PROVIDERS = [p.strip() for p in os.environ.get("ASKEBI_PROVIDERS", "claude,claude-b").split(",") if p.strip()]
CLAUDE_B_DIR = os.environ.get("ASKEBI_CLAUDE_B_DIR", "~/.claude-b")

SQL_ROW_LIMIT = int(os.environ.get("ASKEBI_SQL_ROW_LIMIT", "200"))
SQL_TIMEOUT_S = float(os.environ.get("ASKEBI_SQL_TIMEOUT_S", "5"))
MAX_STEPS = int(os.environ.get("ASKEBI_MAX_STEPS", "8"))
