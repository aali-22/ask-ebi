"""Re-grade finished runs with the current graders and gold answers (no model calls), rewriting grades and summary.

    uv run python -m evals.regrade runs/test-full-opus runs/test-agent_sql-opus ...
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from evals.gate import regrade
from evals.report import summarize


def main(runs: list[Path]) -> None:
    for run in runs:
        tf = run / "traces.jsonl"
        recs = regrade([json.loads(line) for line in tf.read_text().splitlines() if line.strip()])
        tf.write_text("".join(json.dumps(r, default=str) + "\n" for r in recs))
        old = json.loads((run / "summary.json").read_text()) if (run / "summary.json").exists() else {}
        s = summarize(recs)
        s.update({k: old[k] for k in ("run_id", "config", "model", "effort", "prompt", "split") if k in old})
        (run / "summary.json").write_text(json.dumps(s, indent=2))
        print(f"{run.name}: overall {old.get('accuracy_overall')} -> {s['accuracy_overall']}")


if __name__ == "__main__":
    main([Path(p) for p in sys.argv[1:]])
