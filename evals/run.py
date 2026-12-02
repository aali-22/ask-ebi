"""Run one agent config over the golden set, grade every answer, and write traces + a summary.

    uv run python -m evals.run --config full --split dev --workers 4
    uv run python -m evals.run --config full --split test --run-id full-test   # resumes if the run exists

Each run folder holds traces.jsonl (one full trace per question: every model step, tool call, SQL, tokens, latency,
grade) and summary.json. A question whose model call failed for infrastructure reasons (usage limit, timeout) is
recorded as infra_error and re-run on the next resume; it is never scored as a wrong answer.
"""
from __future__ import annotations

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime

from askebi import config
from askebi.agent.loop import CONFIGS, ask
from evals import freeze
from evals.grade import grade
from evals.report import summarize

_write = threading.Lock()


def run(cfg_name: str, split: str, workers: int, run_id: str | None, limit: int | None, tiers: set[str] | None,
        ids: set[str] | None, model: str | None, effort: str | None, prompt: str | None) -> dict:
    cfg = CONFIGS[cfg_name]
    if model:
        cfg = replace(cfg, model=model)
    if effort:
        cfg = replace(cfg, effort=effort)
    if prompt:
        cfg = replace(cfg, prompt=prompt)
    items = freeze.load(split, tiers, ids)[: limit or None]
    run_id = run_id or f"{cfg_name}-{split}-{datetime.now():%Y%m%d-%H%M%S}"
    out = config.RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    tf = out / "traces.jsonl"
    done = {}
    if tf.exists():
        for line in tf.read_text().splitlines():
            r = json.loads(line)
            if r["grade"]["outcome"] != "infra_error":
                done[r["id"]] = r
        tf.write_text("".join(json.dumps(r) + "\n" for r in done.values()))  # drop infra errors, they re-run
    todo = [i for i in items if i["id"] not in done]
    print(f"{run_id}: {len(items)} items, {len(done)} done, {len(todo)} to run, {workers} workers, model {cfg.model}")
    (out / "config.json").write_text(json.dumps({"config": cfg.__dict__, "split": split, "n": len(items)}, indent=2))

    def one(item: dict) -> dict:
        res = ask(item["question"], cfg)
        g = grade(item, res.trace)
        rec = {"id": item["id"], "tier": item["tier"], "split": item["split"], "question": item["question"],
               "gold": item.get("gold"), "expect_status": item["expect_status"], "grade": g, "trace": res.trace}
        with _write:
            with tf.open("a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        return rec

    infra = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(one, i): i for i in todo}
        for n, fut in enumerate(as_completed(futs), 1):
            rec = fut.result()
            o = rec["grade"]["outcome"]
            infra += o == "infra_error"
            mark = {"correct": "ok", "infra_error": "INFRA"}.get(o, o.upper())
            print(f"[{n}/{len(todo)}] {rec['id']:<8} {mark:<14} {rec['trace']['totals']['latency_ms'] / 1000:5.1f}s  "
                  f"{rec['question'][:70]}", flush=True)
    recs = [json.loads(line) for line in tf.read_text().splitlines()]
    summary = summarize(recs)
    summary.update(run_id=run_id, config=cfg_name, model=cfg.model, effort=cfg.effort, prompt=cfg.prompt, split=split)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in ("n", "accuracy_answerable", "refusal_rate_unanswerable",
                                              "confident_wrong_rate", "infra_errors")}, indent=2))
    if infra:
        print(f"{infra} infra errors: run the same command with --run-id {run_id} to resume them")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="full", choices=list(CONFIGS))
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--run-id")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tiers", help="comma-separated tiers")
    ap.add_argument("--ids", help="comma-separated item ids")
    ap.add_argument("--model")
    ap.add_argument("--effort")
    ap.add_argument("--prompt")
    a = ap.parse_args()
    run(a.config, a.split, a.workers, a.run_id, a.limit, set(a.tiers.split(",")) if a.tiers else None,
        set(a.ids.split(",")) if a.ids else None, a.model, a.effort, a.prompt)


if __name__ == "__main__":
    main()
