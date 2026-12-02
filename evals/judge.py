"""LLM judge for the one thing code cannot check: is the answer's prose faithful to the evidence?

Values are graded deterministically (evals/grade.py). The judge reads the question, the answer sentence and caveats,
and the rows of every cited query, and says whether each claim in the prose is supported (or is a correct statement
about what the data covers). It is validated against hand labels (evals/label.py) before its numbers are reported.

    uv run python -m evals.judge runs/test-full-opus              # judge every answered item
    uv run python -m evals.judge runs/test-full-opus --agreement  # judge vs hand labels: agreement and Cohen's kappa
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from askebi.agent.backends import Chain

JUDGE_MODEL = "claude-sonnet-5-5"
LABELS = Path(__file__).parent / "labels" / "faithfulness.jsonl"

SYSTEM = """You check answers written by a stats assistant against the SQL results it cited. You do not know the true
answer and must not use outside knowledge about the NBA.

An answer is FAITHFUL when every factual claim in its answer and caveats text is supported by what the assistant
saw: the cited query rows, the other tool results shown (player and team lookups, knowledge-base sections), or the
data facts it was given (listed under DATA FACTS). Rounding of numbers that appear in the rows is fine, and so is
naming a player or team that a lookup in the tool results resolved. A claim is UNSUPPORTED when a number, name, date
or comparison does not appear in or follow directly from those sources, or when the text says something they
contradict.

Return JSON: faithful (true/false), unsupported (list of the unsupported claims, empty when faithful), reason (one
sentence)."""
SCHEMA = {"type": "object", "properties": {"faithful": {"type": "boolean"},
                                           "unsupported": {"type": "array", "items": {"type": "string"}},
                                           "reason": {"type": "string"}},
          "required": ["faithful", "unsupported", "reason"], "additionalProperties": False}


def load_run(run: Path) -> list[dict]:
    return [json.loads(line) for line in (run / "traces.jsonl").read_text().splitlines() if line.strip()]


def judgeable(r: dict) -> bool:
    return r["trace"]["answer"]["status"] in ("answered", "partial") and r["tier"] != "injection"


DATA_FACTS = """NBA regular-season games only, 2020-21 through the snapshot date 2026-11-30 (2026-27 in progress).
No playoffs, play-in or preseason. Seasons are labelled like '2025-26'. Individual stats exist per game only; period
scores are team totals. Leads and deficits are measured at substitution boundaries; in games whose lineup data does
not add up to the final score (flow_ok = 0) the lead and deficit columns are NULL, so those games drop out of lead or
deficit counts. The source counts the NBA Cup championship game as a regular-season game from 2023-24 on, so
finalists can show 83 games."""


def render(r: dict) -> str:
    t = r["trace"]
    a = t["answer"]
    lookups = [f"{tc['name']}({next(iter(tc['args'].values()), '')}): {tc['result'][:600]}"
               for s in t["steps"] for tc in s["tool_calls"] if tc["name"] != "run_sql"]
    parts = [f"DATA FACTS: {DATA_FACTS}", f"QUESTION: {r['question']}", f"ANSWER: {a['answer']}",
             f"VALUE: {a.get('value')}", f"CAVEATS: {a.get('caveats') or '(none)'}",
             "OTHER TOOL RESULTS:\n" + ("\n".join(lookups) if lookups else "(none)"), "CITED QUERIES:"]
    for qid in a.get("evidence") or []:
        q = t["sql"].get(qid)
        if not q:
            parts.append(f"[{qid}] (not run)")
            continue
        rows = "\n".join(" | ".join(str(v) for v in row) for row in q["rows"][:25])
        parts.append(f"[{qid}] {' '.join(q['sql'].split())}\n{' | '.join(q['columns'])}\n{rows}")
    return "\n\n".join(parts)


def judge_one(chain: Chain, r: dict) -> dict:
    out, usage, _ = chain.complete(SYSTEM, render(r), SCHEMA)
    return {"id": r["id"], **out, "cost_usd": usage.cost_usd}


def judge_run(run: Path, workers: int = 4) -> list[dict]:
    chain = Chain(model=JUDGE_MODEL, effort="medium")
    items = [r for r in load_run(run) if judgeable(r)]
    with ThreadPoolExecutor(workers) as pool:
        res = list(pool.map(lambda r: judge_one(chain, r), items))
    (run / "judge.jsonl").write_text("".join(json.dumps(x) + "\n" for x in res))
    return res


def kappa(a: list[bool], b: list[bool]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def agreement(run: Path) -> dict:
    judged = {j["id"]: j for j in map(json.loads, (run / "judge.jsonl").read_text().splitlines())}
    labels = {l["id"]: l for l in map(json.loads, LABELS.read_text().splitlines()) if l["run"] == run.name}
    ids = sorted(set(judged) & set(labels))
    if not ids:
        return {"n": 0}
    h = [labels[i]["faithful"] for i in ids]
    j = [judged[i]["faithful"] for i in ids]
    return {"n": len(ids), "agreement_pct": round(100 * sum(x == y for x, y in zip(h, j)) / len(ids), 1),
            "cohens_kappa": kappa(h, j), "human_faithful_pct": round(100 * sum(h) / len(h), 1),
            "judge_faithful_pct": round(100 * sum(j) / len(j), 1),
            "disagreements": [i for i, x, y in zip(ids, h, j) if x != y]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--agreement", action="store_true")
    a = ap.parse_args()
    if a.agreement:
        print(json.dumps(agreement(a.run), indent=2))
    else:
        res = judge_run(a.run)
        print(f"judged {len(res)}: faithful {sum(r['faithful'] for r in res)} "
              f"({100 * sum(r['faithful'] for r in res) / max(1, len(res)):.1f}%)")
