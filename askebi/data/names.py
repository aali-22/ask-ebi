"""Backfill display names for players the source has box scores for but no name (players gone before names were kept).

One request per second to ESPN's public athlete endpoint, cached in data/cache/player_names.json so it runs once.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/athletes/{id}"
UA = "ask-ebi/0.1 (stats research; polite: 1 request per second)"


def load(cache: Path) -> dict[str, dict]:
    try:
        return json.loads(cache.read_text())
    except (OSError, ValueError):
        return {}


def backfill(player_ids: list[str], cache: Path, delay: float = 1.0, log=print) -> dict[str, dict]:
    """player_ids like 'nba:p3975'. Returns {player_id: {"name", "short"}} for every id resolved so far."""
    got = load(cache)
    todo = [p for p in player_ids if p not in got]
    for i, pid in enumerate(todo, 1):
        espn_id = pid.split(":p", 1)[1]
        req = urllib.request.Request(URL.format(id=espn_id), headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.loads(r.read())
            got[pid] = {"name": d.get("displayName") or d.get("fullName") or "", "short": d.get("shortName") or ""}
        except Exception as e:  # a miss stays a miss; the build reports it
            got[pid] = {"name": "", "short": "", "error": str(e)[:120]}
        if i % 25 == 0 or i == len(todo):
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(got, indent=0, sort_keys=True))
            log(f"names: {i}/{len(todo)}")
        time.sleep(delay)
    return got
