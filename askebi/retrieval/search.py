"""Hybrid search: BM25 (SQLite FTS5) + dense vectors (sqlite-vec) + fuzzy name match, fused by reciprocal rank.

Each signal returns a ranked list; RRF adds 1 / (60 + rank) per list. Modes let the eval compare signals:
'bm25', 'dense', 'fuzzy', 'hybrid' (all three).
"""
from __future__ import annotations

import difflib
import re
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass

from askebi import config
from askebi.retrieval.embed import embed

RRF_K = 60
PRIOR_WEIGHT = 0.004  # hybrid only: a player who agrees across signals scores ~0.045+, so this reorders near-ties
                      # (two names that match equally well) without overriding a clear match
_local = threading.local()


@dataclass
class Hit:
    id: str
    kind: str
    title: str
    ref: str | None
    text: str
    score: float


def _conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        import sqlite_vec

        if not config.INDEX_DB.exists():
            raise FileNotFoundError(f"{config.INDEX_DB} not found: run `uv run python -m askebi.retrieval.index`")
        c = sqlite3.connect(f"file:{config.INDEX_DB}?mode=ro", uri=True)
        c.enable_load_extension(True)
        sqlite_vec.load(c)
        c.enable_load_extension(False)
        _local.conn = c
    return c


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def _fts_query(q: str) -> str | None:
    toks = [t for t in re.findall(r"[a-z0-9]+", fold(q)) if len(t) > 1]
    return " OR ".join(f'"{t}"' for t in toks) or None


def _bm25(q: str, kinds: tuple[str, ...], n: int) -> list[int]:
    fq = _fts_query(q)
    if not fq:
        return []
    rows = _conn().execute(
        f"SELECT f.rowid FROM fts f JOIN chunks c ON c.rowid = f.rowid WHERE fts MATCH ? "
        f"AND c.kind IN ({','.join('?' * len(kinds))}) ORDER BY bm25(fts, 5.0, 1.0) LIMIT ?", (fq, *kinds, n)).fetchall()
    return [r[0] for r in rows]


def _dense(q: str, kinds: tuple[str, ...], n: int) -> list[int]:
    v = embed([q], query=True)[0]
    rows = _conn().execute("SELECT rowid FROM vec WHERE embedding MATCH ? AND k = ? ORDER BY distance",
                           (v.tobytes(), n * 4)).fetchall()
    ids = [r[0] for r in rows]
    if not ids:
        return []
    kind_of = dict(_conn().execute(f"SELECT rowid, kind FROM chunks WHERE rowid IN ({','.join('?' * len(ids))})", ids))
    return [i for i in ids if kind_of.get(i) in kinds][:n]


def _fuzzy(q: str, kinds: tuple[str, ...], n: int) -> list[int]:
    """Character-level similarity on titles: catches typos the other two miss ('Antetokoumpo')."""
    names = [k for k in kinds if k in ("player", "team")]
    if not names:
        return []
    qf = fold(q)
    rows = _conn().execute(f"SELECT rowid, title, text FROM chunks WHERE kind IN ({','.join('?' * len(names))})",
                           names).fetchall()
    scored = []
    for rowid, title, text in rows:
        also = re.search(r"Also(?: called)?: (.*?)\. (?:Teams|[A-Z][a-z]+ern Conference)", text)
        cands = [fold(title)] + ([fold(a) for a in also.group(1).split(", ")] if also else [])
        s = max(difflib.SequenceMatcher(None, qf, c).ratio() for c in cands if c)
        scored.append((s, rowid))
    scored.sort(reverse=True)
    return [r for s, r in scored[:n] if s >= 0.6]


def search(query: str, kinds: tuple[str, ...] = ("doc",), k: int = 5, mode: str = "hybrid") -> list[Hit]:
    n = max(20, k * 4)
    lists = []
    if mode in ("bm25", "hybrid"):
        lists.append(_bm25(query, kinds, n))
    if mode in ("dense", "hybrid"):
        lists.append(_dense(query, kinds, n))
    if mode in ("fuzzy", "hybrid"):
        lists.append(_fuzzy(query, kinds, n))
    score: dict[int, float] = {}
    for lst in lists:
        for rank, rowid in enumerate(lst):
            score[rowid] = score.get(rowid, 0.0) + 1.0 / (RRF_K + rank + 1)
    if mode == "hybrid" and score and "player" in kinds:
        ids = list(score)
        prior = dict(_conn().execute(f"SELECT rowid, prior FROM chunks WHERE rowid IN ({','.join('?' * len(ids))})", ids))
        for rowid in ids:
            score[rowid] += PRIOR_WEIGHT * (prior.get(rowid) or 0.0)
    top = sorted(score.items(), key=lambda kv: -kv[1])[:k]
    if not top:
        return []
    rows = {r[0]: r for r in _conn().execute(
        f"SELECT rowid, id, kind, title, ref, text FROM chunks WHERE rowid IN ({','.join('?' * len(top))})",
        [t[0] for t in top])}
    return [Hit(id=rows[r][1], kind=rows[r][2], title=rows[r][3], ref=rows[r][4], text=rows[r][5], score=round(s, 5))
            for r, s in top]
