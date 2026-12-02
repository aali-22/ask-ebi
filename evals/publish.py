"""Copy finished runs into results/ (committed): summary, config and gzipped traces, plus the comparison tables.

    uv run python -m evals.publish test-single_shot-opus test-agent_sql-opus ...
"""
from __future__ import annotations

import gzip
import json
import shutil
import sys
from pathlib import Path

from askebi import config
from evals.report import table

RESULTS = Path(__file__).resolve().parents[1] / "results"


def publish(run_ids: list[str]) -> None:
    for rid in run_ids:
        src, dst = config.RUNS_DIR / rid, RESULTS / rid
        dst.mkdir(parents=True, exist_ok=True)
        for f in ("summary.json", "config.json", "judge.jsonl"):
            if (src / f).exists():
                shutil.copy(src / f, dst / f)
        (dst / "traces.jsonl.gz").write_bytes(gzip.compress((src / "traces.jsonl").read_bytes(), mtime=0))
        print(f"published {rid}: {json.loads((src / 'summary.json').read_text())['accuracy_overall']}% overall")
    (RESULTS / "comparison.md").write_text(table([RESULTS / r for r in run_ids]) + "\n")


if __name__ == "__main__":
    publish(sys.argv[1:])
