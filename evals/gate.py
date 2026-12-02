"""CI regression gate: re-grade the committed eval runs with the current graders and enforce the thresholds.

    uv run python -m evals.gate

A pull request fails when (1) any committed run listed in evals/thresholds.yaml scores below its floor, or (2) the
re-graded numbers differ from the committed summary.json, which means a grader or gold answer changed without the
results being re-run. Live model runs happen locally (zero API spend) and are committed under results/.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import yaml

from evals import freeze
from evals.grade import grade
from evals.report import summarize

ROOT = Path(__file__).resolve().parents[1]


def load_traces(run_dir: Path) -> list[dict]:
    f = run_dir / "traces.jsonl.gz"
    text = gzip.decompress(f.read_bytes()).decode() if f.exists() else (run_dir / "traces.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def regrade(recs: list[dict]) -> list[dict]:
    gold = {i["id"]: i for i in freeze.load()}
    out = []
    for r in recs:
        item = gold.get(r["id"])
        if item is None:
            raise SystemExit(f"{r['id']} is in a committed run but not in the golden set")
        out.append({**r, "grade": grade(item, r["trace"])})
    return out


def main() -> int:
    cfg = yaml.safe_load((ROOT / "evals" / "thresholds.yaml").read_text())
    failures = []
    for run, floors in cfg["runs"].items():
        d = ROOT / "results" / run
        if not d.exists():
            failures.append(f"{run}: results/{run} missing")
            continue
        s = summarize(regrade(load_traces(d)))
        committed = json.loads((d / "summary.json").read_text())
        for k, floor in floors.items():
            kind, metric = k.split(":", 1)
            v = s.get(metric)
            if v is None:
                failures.append(f"{run}: {metric} missing")
            elif (kind == "min" and v < floor) or (kind == "max" and v > floor):
                failures.append(f"{run}: {metric} = {v} breaks {kind} {floor}")
            if committed.get(metric) is not None and v is not None and abs(committed[metric] - v) > 0.05:
                failures.append(f"{run}: {metric} re-grades to {v}, committed {committed[metric]} (grader or gold changed)")
        print(f"{run}: " + ", ".join(f"{k.split(':')[1]}={s.get(k.split(':')[1])}" for k in floors))
    for f in failures:
        print("FAIL", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
