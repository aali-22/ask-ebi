"""Build the frozen stats snapshot (data/askebi.db) the agent queries.

Reads the EBI pipeline's NBA history (ESPN game summaries: results, box scores, lineup stints) read-only and writes a small
semantic layer with names people use: teams, players, games, player_games, team_games, period_scores, stints,
stint_players. Only games on or before SNAPSHOT_DATE (US Eastern) are kept, so gold answers never drift.

    uv run python -m askebi.data.build
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from askebi import config
from askebi.data import names as name_backfill
from askebi.data.teams import BY_ESPN_ID, TEAMS

ET = ZoneInfo("America/New_York")

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE teams (team TEXT PRIMARY KEY, city TEXT, name TEXT, full_name TEXT, conference TEXT, division TEXT);
CREATE TABLE players (player_id TEXT PRIMARY KEY, name TEXT, short_name TEXT, last_team TEXT,
                      first_game_date TEXT, last_game_date TEXT, games_played INTEGER);
CREATE TABLE games (game_id INTEGER PRIMARY KEY, season TEXT, season_end_year INTEGER, game_date TEXT, tipoff_utc TEXT,
                    home_team TEXT, away_team TEXT, home_score INTEGER, away_score INTEGER, winner TEXT, loser TEXT,
                    margin INTEGER, overtime_periods INTEGER, home_max_lead INTEGER, away_max_lead INTEGER,
                    flow_ok INTEGER);
CREATE TABLE team_games (game_id INTEGER, team TEXT, opponent TEXT, is_home INTEGER, season TEXT, game_date TEXT,
                         pts INTEGER, opp_pts INTEGER, won INTEGER, margin INTEGER, fga INTEGER, fta INTEGER,
                         oreb INTEGER, tov INTEGER, fg3a INTEGER, max_lead INTEGER, max_deficit INTEGER,
                         PRIMARY KEY (game_id, team));
CREATE TABLE player_games (game_id INTEGER, player_id TEXT, player_name TEXT, team TEXT, opponent TEXT,
                           is_home INTEGER, season TEXT, game_date TEXT, started INTEGER, played INTEGER,
                           minutes REAL, pts INTEGER, reb INTEGER, oreb INTEGER, dreb INTEGER, ast INTEGER,
                           stl INTEGER, blk INTEGER, tov INTEGER, pf INTEGER, fgm INTEGER, fga INTEGER, fg3m INTEGER,
                           fg3a INTEGER, ftm INTEGER, fta INTEGER, plus_minus INTEGER, team_won INTEGER,
                           PRIMARY KEY (game_id, player_id));
CREATE TABLE period_scores (game_id INTEGER, team TEXT, period INTEGER, pts INTEGER, PRIMARY KEY (game_id, team, period));
CREATE TABLE stints (game_id INTEGER, stint_no INTEGER, period INTEGER, start_sec REAL, end_sec REAL, seconds REAL,
                     home_pts INTEGER, away_pts INTEGER, home_score_end INTEGER, away_score_end INTEGER,
                     PRIMARY KEY (game_id, stint_no));
CREATE TABLE stint_players (game_id INTEGER, stint_no INTEGER, team TEXT, player_id TEXT);
"""

INDEXES = """
CREATE INDEX ix_pg_player ON player_games (player_id, season);
CREATE INDEX ix_pg_name ON player_games (player_name);
CREATE INDEX ix_pg_team ON player_games (team, season);
CREATE INDEX ix_tg_team ON team_games (team, season);
CREATE INDEX ix_games_date ON games (game_date);
CREATE INDEX ix_games_season ON games (season);
CREATE INDEX ix_sp_player ON stint_players (player_id, game_id, stint_no);
CREATE INDEX ix_sp_stint ON stint_players (game_id, stint_no, team);
"""


def season_label(end_year: int) -> str:
    return f"{end_year - 1}-{str(end_year)[-2:]}"


def et_date(utc: str) -> str:
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(ET).date().isoformat()


def build(snapshot: str = config.SNAPSHOT_DATE, fetch_names: bool = True, log=print) -> dict:
    t0 = time.time()
    src = sqlite3.connect(f"file:{config.SOURCE_DB}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    out_path = config.STATS_DB
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    out = sqlite3.connect(tmp)
    out.executescript(SCHEMA)

    out.executemany("INSERT INTO teams VALUES (?,?,?,?,?,?)",
                    [(a, city, name, f"{city} {name}" if city != "LA" else f"LA {name}", conf, div)
                     for a, _, city, name, conf, div, _al in TEAMS])

    # games in the snapshot
    games: dict[int, dict] = {}
    for r in src.execute("SELECT * FROM nba_result WHERE season_type = 2 ORDER BY start"):
        d = et_date(r["start"])
        if d > snapshot or r["home_score"] is None:
            continue
        home, away = BY_ESPN_ID[int(r["home"])][0], BY_ESPN_ID[int(r["away"])][0]
        games[int(r["id"])] = dict(game_id=int(r["id"]), season=season_label(r["season"]), season_end_year=r["season"],
                              game_date=d, tipoff_utc=r["start"], home_team=home, away_team=away,
                              home_score=r["home_score"], away_score=r["away_score"],
                              overtime_periods=max(0, (r["periods"] or 4) - 4))
    log(f"games: {len(games)}")

    # flow from lineup stints: running score after each stint -> largest lead each way, period scores
    stints = defaultdict(list)
    for r in src.execute("SELECT game, n, period, start, end, home, away, home_pts, away_pts FROM nba_stint_row "
                         "ORDER BY game, n"):
        if int(r["game"]) in games:
            stints[int(r["game"])].append(r)
    stint_rows, sp_rows, period_rows = [], [], []
    for gid, g in games.items():
        hs = as_ = 0
        hi = lo = 0
        per = defaultdict(lambda: [0, 0])
        for s in stints.get(gid, []):
            hs += s["home_pts"] or 0
            as_ += s["away_pts"] or 0
            hi, lo = max(hi, hs - as_), min(lo, hs - as_)
            per[s["period"]][0] += s["home_pts"] or 0
            per[s["period"]][1] += s["away_pts"] or 0
            stint_rows.append((gid, s["n"], s["period"], s["start"], s["end"], (s["end"] or 0) - (s["start"] or 0),
                               s["home_pts"], s["away_pts"], hs, as_))
            for side, team in (("home", g["home_team"]), ("away", g["away_team"])):
                for pid in (s[side] or "").split(","):
                    if pid:
                        sp_rows.append((gid, s["n"], team, pid))
        ok = bool(stints.get(gid)) and hs == g["home_score"] and as_ == g["away_score"]
        g.update(home_max_lead=hi if ok else None, away_max_lead=-lo if ok else None, flow_ok=int(ok))
        if ok:
            for p, (h, a) in per.items():
                period_rows += [(gid, g["home_team"], p, h), (gid, g["away_team"], p, a)]
        win_home = g["home_score"] > g["away_score"]
        g.update(winner=g["home_team"] if win_home else g["away_team"],
                 loser=g["away_team"] if win_home else g["home_team"],
                 margin=abs(g["home_score"] - g["away_score"]))
    cols = list(next(iter(games.values())).keys())
    out.executemany(f"INSERT INTO games ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [tuple(g[c] for c in cols) for g in games.values()])
    out.executemany("INSERT INTO stints VALUES (?,?,?,?,?,?,?,?,?,?)", stint_rows)
    out.executemany("INSERT INTO stint_players VALUES (?,?,?,?)", sp_rows)
    out.executemany("INSERT INTO period_scores VALUES (?,?,?,?)", period_rows)
    log(f"stints: {len(stint_rows)}  stint_players: {len(sp_rows)}  flow_ok: {sum(g['flow_ok'] for g in games.values())}")

    # team games
    tbox = {(int(r["game"]), int(r["team"])): r for r in src.execute("SELECT * FROM nba_team_box")}
    tg_rows = []
    for gid, g in games.items():
        for side, team, opp in (("home", g["home_team"], g["away_team"]), ("away", g["away_team"], g["home_team"])):
            pts = g[f"{side}_score"]
            opp_pts = g["away_score" if side == "home" else "home_score"]
            espn_id = next(t[1] for t in TEAMS if t[0] == team)
            b = tbox.get((gid, espn_id))
            lead = g["home_max_lead"] if side == "home" else g["away_max_lead"]
            deficit = g["away_max_lead"] if side == "home" else g["home_max_lead"]
            tg_rows.append((gid, team, opp, int(side == "home"), g["season"], g["game_date"], pts, opp_pts,
                            int(pts > opp_pts), pts - opp_pts, b["fga"] if b else None, b["fta"] if b else None,
                            b["oreb"] if b else None, b["tov"] if b else None, b["fg3a"] if b else None, lead, deficit))
    out.executemany("INSERT INTO team_games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", tg_rows)

    # players: stored names, then the backfill for the rest
    names = {r["player"]: (r["name"], r["short"]) for r in src.execute("SELECT player, name, short FROM nba_player")}
    box = [dict(r, game=int(r["game"]), team=int(r["team"])) for r in src.execute("SELECT * FROM nba_player_box")
           if int(r["game"]) in games]
    missing = sorted({r["player"] for r in box} - set(names))
    cache = config.CACHE_DIR / "player_names.json"
    filled = name_backfill.backfill(missing, cache, log=log) if fetch_names else name_backfill.load(cache)
    for pid, v in filled.items():
        if v.get("name") and pid not in names:
            names[pid] = (v["name"], v.get("short") or "")
    pg_rows = []
    seen: dict[str, dict] = {}
    for r in box:
        g = games[r["game"]]
        team = BY_ESPN_ID[r["team"]][0]
        home = team == g["home_team"]
        opp = g["away_team"] if home else g["home_team"]
        pname = names.get(r["player"], (None, None))[0]
        pg_rows.append((r["game"], r["player"], pname, team, opp, int(home), g["season"], g["game_date"], r["starter"],
                        r["played"], r["min"], r["pts"], (r["oreb"] or 0) + (r["dreb"] or 0) if r["played"] else None,
                        r["oreb"], r["dreb"], r["ast"], r["stl"], r["blk"], r["tov"], r["pf"], r["fgm"], r["fga"],
                        r["fg3m"], r["fg3a"], r["ftm"], r["fta"], r["pm"], int(g["winner"] == team)))
        if r["played"]:
            s = seen.setdefault(r["player"], {"first": g["game_date"], "last": g["game_date"], "team": team, "n": 0})
            s["n"] += 1
            if g["game_date"] < s["first"]:
                s["first"] = g["game_date"]
            if g["game_date"] >= s["last"]:
                s["last"], s["team"] = g["game_date"], team
    out.executemany(f"INSERT INTO player_games VALUES ({','.join('?' * 28)})", pg_rows)
    all_ids = {r["player"] for r in box}
    out.executemany("INSERT INTO players VALUES (?,?,?,?,?,?,?)",
                    [(pid, names.get(pid, (None, None))[0], names.get(pid, (None, None))[1],
                      seen.get(pid, {}).get("team"), seen.get(pid, {}).get("first"), seen.get(pid, {}).get("last"),
                      seen.get(pid, {}).get("n", 0)) for pid in sorted(all_ids)])
    unnamed = sum(1 for pid in all_ids if not names.get(pid, (None,))[0])
    out.executescript(INDEXES)
    stats = {"snapshot_date": snapshot, "games": len(games), "player_games": len(pg_rows), "players": len(all_ids),
             "players_unnamed": unnamed, "stints": len(stint_rows), "seasons": sorted({g["season"] for g in games.values()}),
             "source": "ESPN game summaries via the EBI data pipeline (regular season only)",
             "built_at": datetime.now(ET).isoformat(timespec="seconds")}
    out.executemany("INSERT INTO meta VALUES (?,?)", [(k, json.dumps(v) if isinstance(v, list) else str(v))
                                                       for k, v in stats.items()])
    out.commit()
    out.execute("VACUUM")
    out.close()
    tmp.replace(out_path)
    log(f"built {out_path} in {time.time() - t0:.1f}s: {stats}")
    return stats


if __name__ == "__main__":
    import sys
    build(fetch_names="--no-fetch" not in sys.argv)
