"""Hand-label answers for faithfulness, to validate the LLM judge. You label; the judge is scored against you.

    uv run python -m evals.label runs/test-full-opus --n 50

Shows one answer at a time with the rows it cited. Keys: y = faithful, n = has an unsupported claim, s = skip,
q = quit (progress is saved after every label). Items are sampled with a fixed seed, so the sample is reproducible.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from evals.judge import LABELS, judgeable, load_run, render


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--n", type=int, default=50)
    a = ap.parse_args()
    items = [r for r in load_run(a.run) if judgeable(r)]
    random.Random(7).shuffle(items)
    items = items[: a.n]
    done = set()
    if LABELS.exists():
        done = {(l["run"], l["id"]) for l in map(json.loads, LABELS.read_text().splitlines())}
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    todo = [r for r in items if (a.run.name, r["id"]) not in done]
    print(f"{len(items) - len(todo)} of {len(items)} already labelled. Judge only the prose against the rows.\n")
    for i, r in enumerate(todo, 1):
        print("=" * 100)
        print(f"[{i}/{len(todo)}] {r['id']}\n")
        print(render(r))
        while True:
            k = input("\nfaithful? [y/n/s/q] ").strip().lower()
            if k in ("y", "n", "s", "q"):
                break
        if k == "q":
            return
        if k == "s":
            continue
        note = input("note (optional): ").strip() if k == "n" else ""
        with LABELS.open("a") as f:
            f.write(json.dumps({"run": a.run.name, "id": r["id"], "faithful": k == "y", "note": note}) + "\n")


if __name__ == "__main__":
    main()
