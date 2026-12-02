"""Every non-correct answer in a run, with what it said, the gold answer and the SQL it ran: input to the failure review.

    uv run python -m evals.failures runs/test-full-opus
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main(run: Path) -> None:
    for line in (run / "traces.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["grade"]["outcome"] == "correct":
            continue
        t, a = r["trace"], r["trace"]["answer"]
        print("=" * 110)
        print(f"{r['id']} [{r['tier']}] {r['grade']['outcome']}  gold={r.get('gold')}  got={a.get('value')}  status={a['status']}")
        print(f"Q: {r['question']}")
        print(f"A: {a['answer']}")
        if a.get("caveats"):
            print(f"caveats: {a['caveats']}")
        for qid, q in t["sql"].items():
            mark = "*" if qid in (a.get("evidence") or []) else " "
            print(f" {mark}{qid}: {' '.join(q['sql'].split())[:400]}")
            if q.get("error"):
                print(f"      error: {q['error'][:150]}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
