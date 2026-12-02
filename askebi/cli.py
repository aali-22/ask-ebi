"""askebi "question"  -> answer, evidence SQL and a short trace summary."""
from __future__ import annotations

import argparse
import json

from askebi.agent.loop import CONFIGS, ask


def main() -> None:
    ap = argparse.ArgumentParser(prog="askebi")
    ap.add_argument("question")
    ap.add_argument("--config", default="full", choices=list(CONFIGS))
    ap.add_argument("--trace", action="store_true", help="print the full trace as JSON")
    a = ap.parse_args()
    res = ask(a.question, CONFIGS[a.config])
    if a.trace:
        print(json.dumps(res.trace, indent=2, default=str))
        return
    ans = res.answer
    print(f"[{ans.status}] {ans.answer}")
    if ans.caveats:
        print(f"  caveats: {ans.caveats}")
    for qid in ans.evidence:
        q = res.trace["sql"].get(qid)
        if q:
            print(f"  {qid}: {' '.join(q['sql'].split())}")
    t = res.trace["totals"]
    print(f"  {t['steps']} steps, {t['sql_calls']} SQL, {t['latency_ms'] / 1000:.1f}s, "
          f"{t['input_tokens']} in / {t['output_tokens']} out tokens, grounded={res.trace['validation']['grounded']}")


if __name__ == "__main__":
    main()
