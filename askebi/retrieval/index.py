"""Build the retrieval index (data/index.db): one table of chunks, an FTS5 keyword index and a sqlite-vec vector index.

Chunks: every '## ' section of the knowledge base (schema, glossary, methodology), every player (name, short name,
nicknames, teams, years) and every team (name, code, aliases).

    uv run python -m askebi.retrieval.index
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from askebi import config
from askebi.data.nicknames import NICKNAMES
from askebi.data.teams import TEAMS
from askebi.retrieval.embed import DIM, embed


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def kb_chunks(kb_dir: Path = config.KB_DIR) -> list[dict]:
    out = []
    for f in sorted(kb_dir.glob("*.md")):
        doc = f.stem
        parts = re.split(r"^## +", f.read_text(), flags=re.M)
        intro = parts[0].split("\n", 1)[1].strip() if "\n" in parts[0] else ""
        if intro:
            out.append({"id": f"kb:{doc}", "kind": "doc", "title": f"{doc} (overview)", "text": intro, "ref": None})
        for p in parts[1:]:
            head, _, body = p.partition("\n")
            out.append({"id": f"kb:{doc}#{slug(head)}", "kind": "doc", "title": head.strip(),
                        "text": f"{head.strip()}. {body.strip()}", "ref": None})
    return out


def entity_chunks(stats_db: Path = config.STATS_DB) -> list[dict]:
    conn = sqlite3.connect(f"file:{stats_db}?mode=ro", uri=True)
    out = []
    for abbr, _id, city, name, conf, div, aliases in TEAMS:
        out.append({"id": f"team:{abbr}", "kind": "team", "title": f"{city} {name}", "ref": abbr,
                    "text": f"{city} {name} (team code {abbr}). Also: {', '.join(aliases)}. {conf}ern Conference, {div}."})
    teams_by_player: dict[str, list[str]] = {}
    for pid, team in conn.execute("SELECT player_id, team FROM player_games WHERE played = 1 GROUP BY player_id, team "
                                  "ORDER BY player_id, MIN(game_date)"):
        teams_by_player.setdefault(pid, []).append(team)
    for pid, name, short, first, last, n in conn.execute(
            "SELECT player_id, name, short_name, first_game_date, last_game_date, games_played FROM players"):
        if not name:
            continue
        nick = NICKNAMES.get(name, [])
        teams = teams_by_player.get(pid, [])
        span = f"{first[:4]}-{last[:4]}" if first and last else "no games played"
        text = (f"{name} ({short}). " + (f"Also called: {', '.join(nick)}. " if nick else "")
                + f"Teams: {', '.join(teams) or 'none'}. Played {n} games, {span}.")
        # prior: how much of the period the player was in the league, so a surname alone ("Antetokounmpo") or a
        # typo that is close to two names ranks the regular ahead of the two-game call-up
        out.append({"id": f"player:{pid}", "kind": "player", "title": name, "ref": pid, "text": text,
                    "prior": min(n or 0, 400) / 400})
    conn.close()
    return out


def build(path: Path = config.INDEX_DB, log=print) -> int:
    import sqlite_vec

    chunks = kb_chunks() + entity_chunks()
    tmp = path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.executescript(f"""
        CREATE TABLE chunks (rowid INTEGER PRIMARY KEY, id TEXT UNIQUE, kind TEXT, title TEXT, ref TEXT, text TEXT,
                             prior REAL DEFAULT 0);
        CREATE VIRTUAL TABLE fts USING fts5(title, text, content='chunks', content_rowid='rowid',
                                            tokenize='unicode61 remove_diacritics 2');
        CREATE VIRTUAL TABLE vec USING vec0(embedding float[{DIM}]);
    """)
    conn.executemany("INSERT INTO chunks (rowid, id, kind, title, ref, text, prior) VALUES (?,?,?,?,?,?,?)",
                     [(i, c["id"], c["kind"], c["title"], c["ref"], c["text"], c.get("prior", 0.0))
                      for i, c in enumerate(chunks, 1)])
    conn.execute("INSERT INTO fts (rowid, title, text) SELECT rowid, title, text FROM chunks")
    vecs = embed([c["text"] for c in chunks])
    conn.executemany("INSERT INTO vec (rowid, embedding) VALUES (?, ?)",
                     [(i, v.tobytes()) for i, v in enumerate(vecs, 1)])
    conn.commit()
    conn.close()
    tmp.replace(path)
    log(f"index: {len(chunks)} chunks ({sum(c['kind'] == 'doc' for c in chunks)} docs, "
        f"{sum(c['kind'] == 'player' for c in chunks)} players, {sum(c['kind'] == 'team' for c in chunks)} teams)")
    return len(chunks)


if __name__ == "__main__":
    build()
