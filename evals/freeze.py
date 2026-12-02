"""Freeze the golden set: run every gold SQL against the snapshot and store the gold answer next to the question.

    uv run python -m evals.freeze

Questions live in evals/golden/*.yaml (written and checked by hand). The gold answer is never written by a model:
it is whatever the hand-written SQL returns on the frozen snapshot. Each item gets a stable dev/test split.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from askebi import db

GOLDEN = Path(__file__).parent / "golden"
OUT = GOLDEN / "golden.jsonl"


def split_of(qid: str) -> str:
    return "dev" if int(hashlib.sha1(qid.encode()).hexdigest(), 16) % 10 < 4 else "test"


def gold_from(item: dict, r: db.SqlResult):
    if r.error:
        raise ValueError(f"{item['id']}: gold SQL failed: {r.error}")
    if not r.rows:
        raise ValueError(f"{item['id']}: gold SQL returned no rows")
    t = item["answer_type"]
    if t in ("list", "ordered_list"):
        vals = [row[0] for row in r.rows]
        if any(v is None for v in vals):
            raise ValueError(f"{item['id']}: NULL in gold list")
        return vals
    v = r.rows[0][0]
    if v is None:
        raise ValueError(f"{item['id']}: gold value is NULL")
    if t in ("number", "percent"):
        v = float(v)
        if "round" in item:
            v = round(v, item["round"])
        return v
    return str(v)


# NBA Cup championship games: the source counts them as regular-season games, official stats do not. Where leaving
# them out changes a gold answer, the official-stats reading is accepted too (gold_alt).
CUP_FINALS = (401607495, 401734908, 401809839)
GAME_TABLES = ("games", "team_games", "player_games", "period_scores", "stints", "stint_players")


def official_conn():
    """The snapshot with the Cup finals hidden: temp views shadow the tables of the same name."""
    import sqlite3

    from askebi import config
    c = sqlite3.connect(f"file:{config.STATS_DB}?mode=ro", uri=True)
    ids = ",".join(map(str, CUP_FINALS))
    for t in GAME_TABLES:
        c.execute(f"CREATE TEMP VIEW {t} AS SELECT * FROM main.{t} WHERE game_id NOT IN ({ids})")
    return c


def freeze() -> list[dict]:
    conn = db.connect()
    alt = official_conn()
    items = []
    for f in sorted(GOLDEN.glob("*.yaml")):
        for it in yaml.safe_load(f.read_text()):
            it = dict(it)
            it.setdefault("expect_status", "answered")
            it.setdefault("answer_type", "number")
            it["source_file"] = f.name
            it["split"] = split_of(it["id"])
            if it.get("gold_sql"):
                it["gold"] = gold_from(it, db.run_sql(conn, it["gold_sql"], limit=500))
                try:
                    g2 = gold_from(it, db.run_sql(alt, it["gold_sql"], limit=500))
                except ValueError:
                    g2 = None
                if g2 is not None and g2 != it["gold"]:
                    it["gold_alt"] = g2
            elif it["expect_status"] != "cannot_answer":
                raise ValueError(f"{it['id']}: answerable item without gold_sql")
            items.append(it)
    ids = [i["id"] for i in items]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate ids: {sorted(dupes)}")
    OUT.write_text("\n".join(json.dumps(i, sort_keys=True) for i in items) + "\n")
    return items


def load(split: str | None = None, tiers: set[str] | None = None, ids: set[str] | None = None) -> list[dict]:
    items = [json.loads(line) for line in OUT.read_text().splitlines() if line.strip()]
    return [i for i in items if (split in (None, "all") or i["split"] == split)
            and (not tiers or i["tier"] in tiers) and (not ids or i["id"] in ids)]


if __name__ == "__main__":
    items = freeze()
    from collections import Counter
    print(f"froze {len(items)} items -> {OUT}")
    print("tiers:", dict(Counter(i["tier"] for i in items)), "splits:", dict(Counter(i["split"] for i in items)))
