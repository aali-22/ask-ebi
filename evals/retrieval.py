"""Retrieval eval (no model): does each search mode put the right player, team or doc section at the top?

    uv run python -m evals.retrieval

Reports recall@1, recall@5 and MRR for bm25, dense, fuzzy and hybrid on three query sets: player names people type
(nicknames, typos, lower case, suffixes), team names, and definition / coverage questions over the knowledge base.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from askebi.retrieval.search import search

PLAYERS = [  # (query, expected player_id)
    ("Stephen Curry", "nba:p3975"), ("Steph", "nba:p3975"), ("chef curry", "nba:p3975"), ("Steph Curry", "nba:p3975"),
    ("Jimmy Butler", "nba:p6430"), ("Jimmy Buckets", "nba:p6430"), ("LeBron", "nba:p1966"), ("lebron james", "nba:p1966"),
    ("King James", "nba:p1966"), ("Lebron Jmes", "nba:p1966"), ("Giannis", "nba:p3032977"),
    ("Greek Freak", "nba:p3032977"), ("Giannis Antetokoumpo", "nba:p3032977"), ("Antetokounmpo", "nba:p3032977"),
    ("Joker", "nba:p3112335"), ("Nikola Jokic", "nba:p3112335"), ("Jokić", "nba:p3112335"), ("SGA", "nba:p4278073"),
    ("Shai", "nba:p4278073"), ("Shai Gilgeous Alexander", "nba:p4278073"), ("Wemby", "nba:p5104157"),
    ("Victor Wembanyama", "nba:p5104157"), ("Wembanyamma", "nba:p5104157"), ("KD", "nba:p3202"),
    ("Kevin Durant", "nba:p3202"), ("CP3", "nba:p2779"), ("Chris Paul", "nba:p2779"), ("AD", "nba:p6583"),
    ("The Brow", "nba:p6583"), ("Ant Edwards", "nba:p4594268"), ("Anthony Edwards", "nba:p4594268"),
    ("Luka", "nba:p3945274"), ("Luka Doncic", "nba:p3945274"), ("Dončić", "nba:p3945274"), ("Dame", "nba:p6606"),
    ("Damian Lillard", "nba:p6606"), ("Domantis Sabonas", "nba:p3155942"), ("Sabonis", "nba:p3155942"),
    ("Embiid", "nba:p3059318"), ("Joel Embid", "nba:p3059318"), ("Tatum", "nba:p4065648"), ("Jayson Tatum", "nba:p4065648"),
    ("Draymond", "nba:p6589"), ("Klay", "nba:p6475"), ("D-Rose", "nba:p3456"), ("Melo", "nba:p1975"),
    ("Carmelo Anthony", "nba:p1975"), ("The Beard", "nba:p3992"), ("James Harden", "nba:p3992"), ("Brodie", "nba:p3468"),
]
TEAMS = [("Warriors", "GS"), ("Dubs", "GS"), ("Golden State", "GS"), ("GSW", "GS"), ("Lakers", "LAL"),
         ("LA Clippers", "LAC"), ("Sixers", "PHI"), ("Philly", "PHI"), ("76ers", "PHI"), ("Cavs", "CLE"),
         ("Wolves", "MIN"), ("Timberwolves", "MIN"), ("Knicks", "NY"), ("NYK", "NY"), ("Celtics", "BOS"),
         ("Celts", "BOS"), ("Mavs", "DAL"), ("Pels", "NO"), ("NOP", "NO"), ("Spurs", "SA"), ("SAS", "SA"),
         ("Jazz", "UTAH"), ("Wizards", "WSH"), ("Blazers", "POR"), ("Raptors", "TOR"), ("Thunder", "OKC"),
         ("Grizz", "MEM"), ("Nets", "BKN"), ("Hornets", "CHA"), ("Heat", "MIA")]
DOCS = [("came back from 20 down", "kb:glossary#comeback"), ("biggest comeback win", "kb:glossary#comeback"),
        ("true shooting percentage formula", "kb:glossary#true-shooting-percentage"),
        ("TS%", "kb:glossary#true-shooting-percentage"),
        ("effective field goal", "kb:glossary#effective-field-goal-percentage"),
        ("triple-double definition", "kb:glossary#double-double-and-triple-double"),
        ("double double", "kb:glossary#double-double-and-triple-double"),
        ("on the floor together", "kb:glossary#played-together"),
        ("minutes the two shared the court", "kb:glossary#played-together"),
        ("second night of a back-to-back", "kb:glossary#back-to-back"),
        ("are playoff games included", "kb:methodology#what-the-data-does-not-cover"),
        ("referees and attendance", "kb:methodology#what-the-data-does-not-cover"),
        ("player height or college", "kb:methodology#what-the-data-does-not-cover"),
        ("which seasons are covered", "kb:methodology#what-the-data-covers"),
        ("how are leads measured", "kb:methodology#how-leads-and-deficits-are-measured"),
        ("in-season tournament final", "kb:methodology#nba-cup-championship-games"),
        ("2020-21 shortened season", "kb:methodology#2020-21-season-length"),
        ("what does season 2025-26 mean", "kb:glossary#season-names"),
        ("field goal percentage from totals", "kb:glossary#field-goal-percentage"),
        ("blowout margin", "kb:glossary#blowout"), ("plus minus meaning", "kb:glossary#plus-minus"),
        ("quarter scores table", "kb:schema#period-scores"), ("who was on the court in each stint", "kb:schema#stint-players"),
        ("largest deficit a team faced column", "kb:schema#team-games")]
MODES = ["bm25", "dense", "fuzzy", "hybrid"]


def evaluate(queries, kinds, key, mode) -> dict:
    r1 = r5 = mrr = 0.0
    misses = []
    for q, want in queries:
        hits = search(q, kinds, k=5, mode=mode)
        got = [h.ref if key == "ref" else h.id for h in hits]
        if got[:1] == [want]:
            r1 += 1
        if want in got:
            r5 += 1
            mrr += 1 / (got.index(want) + 1)
        else:
            misses.append(q)
    n = len(queries)
    return {"recall@1": round(100 * r1 / n, 1), "recall@5": round(100 * r5 / n, 1), "mrr": round(mrr / n, 3),
            "n": n, "misses": misses}


def main() -> dict:
    out = {}
    for name, qs, kinds, key in (("players", PLAYERS, ("player",), "ref"), ("teams", TEAMS, ("team",), "ref"),
                                 ("docs", DOCS, ("doc",), "id")):
        out[name] = {m: evaluate(qs, kinds, key, m) for m in MODES if not (name == "docs" and m == "fuzzy")}
    lines = ["| Query set | Mode | Recall@1 | Recall@5 | MRR |", "|---|---|---|---|---|"]
    for name, modes in out.items():
        for m, r in modes.items():
            lines.append(f"| {name} (n={r['n']}) | {m} | {r['recall@1']} | {r['recall@5']} | {r['mrr']} |")
    print("\n".join(lines))
    for name, modes in out.items():
        print(f"hybrid misses ({name}):", modes["hybrid"]["misses"])
    if "--save" in sys.argv:
        Path("results").mkdir(exist_ok=True)
        Path("results/retrieval.json").write_text(json.dumps(out, indent=2))
        Path("results/retrieval.md").write_text("\n".join(lines) + "\n")
    return out


if __name__ == "__main__":
    main()
