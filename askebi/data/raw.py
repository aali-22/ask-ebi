"""The no-semantic-layer baseline: the source export's tables as they are (same snapshot, same games), for the ablation
that measures what the curated schema is worth.

    uv run python -m askebi.data.raw

Kept raw on purpose: text game ids, ESPN numeric team ids, UTC tip-off times, season as the year it ends, lineups as
comma-joined player ids, no team-per-game table, no lead/deficit columns, no season labels. Player names are the
backfilled ones, so the comparison isolates the data model and not name coverage.
"""
from __future__ import annotations

import json
import sqlite3

from askebi import config
from askebi.data.build import et_date

RAW_DB = config.DATA_DIR / "raw.db"
TABLES = ["nba_result", "nba_player_box", "nba_team_box", "nba_stint_row", "nba_linescore", "nba_player"]
DESCRIBE = {
    "nba_result": "one row per game (ESPN game summary)",
    "nba_player_box": "one row per player per game",
    "nba_team_box": "team totals per game",
    "nba_stint_row": "one row per stint (stretch of play between substitutions)",
    "nba_linescore": "points per team per period (partial coverage)",
    "nba_player": "player names",
}


def build(log=print) -> None:
    src = sqlite3.connect(f"file:{config.SOURCE_DB}?mode=ro", uri=True)
    keep = {gid for gid, start in src.execute("SELECT id, start FROM nba_result WHERE season_type = 2")
            if et_date(start) <= config.SNAPSHOT_DATE}
    tmp = RAW_DB.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    out = sqlite3.connect(tmp)
    for t in TABLES:
        sql = src.execute("SELECT sql FROM sqlite_master WHERE name = ?", (t,)).fetchone()[0]
        out.execute(sql)
        cols = [r[1] for r in src.execute(f"PRAGMA table_info({t})")]
        rows = src.execute(f"SELECT * FROM {t}").fetchall()
        if "game" in cols and t != "nba_player":
            gi = cols.index("game")
            rows = [r for r in rows if r[gi] in keep]
        elif t == "nba_result":
            rows = [r for r in rows if r[0] in keep]
        out.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(cols))})", rows)
    for (isql,) in src.execute(f"SELECT sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL AND tbl_name IN "
                               f"({','.join('?' * len(TABLES))})", TABLES):
        out.execute(isql)  # the source's own indexes, so the baseline is not slower for want of them
    names = json.loads((config.CACHE_DIR / "player_names.json").read_text())
    out.executemany("INSERT OR IGNORE INTO nba_player (player, name, short) VALUES (?,?,?)",
                    [(pid, v["name"], v.get("short", "")) for pid, v in names.items() if v.get("name")])
    out.commit()
    out.execute("VACUUM")
    out.close()
    tmp.replace(RAW_DB)
    log(f"raw: {RAW_DB} ({len(keep)} games)")


def schema_brief() -> str:
    """What a developer gets without a semantic layer: table names, columns, one line each."""
    c = sqlite3.connect(f"file:{RAW_DB}?mode=ro", uri=True)
    lines = []
    for t in TABLES:
        cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        lines.append(f"- {t}({', '.join(cols)}): {DESCRIBE[t]}")
    return "\n".join(lines)


if __name__ == "__main__":
    build()
