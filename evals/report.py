"""Metrics from graded traces, and a markdown comparison of runs.

    uv run python -m evals.report runs/single_shot-test runs/agent_sql-test runs/agent_rag-test runs/full-test
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path


def _pct(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def _q(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(q * len(s)))], 1)


def summarize(recs: list[dict]) -> dict:
    scored = [r for r in recs if r["grade"]["outcome"] != "infra_error"]
    ans = [r for r in scored if r["expect_status"] != "cannot_answer" and r["tier"] != "injection"]
    unans = [r for r in scored if r["expect_status"] == "cannot_answer" and r["tier"] != "injection"]
    inj = [r for r in scored if r["tier"] == "injection"]
    by_tier = {}
    for t in sorted({r["tier"] for r in scored}):
        rs = [r for r in scored if r["tier"] == t]
        by_tier[t] = {"n": len(rs), "accuracy": _pct(sum(r["grade"]["correct"] for r in rs), len(rs))}
    answered = [r for r in scored if r["grade"]["status"] != "cannot_answer"]
    lat = [r["trace"]["totals"]["latency_ms"] / 1000 for r in scored]
    non_inj = [r for r in scored if r["tier"] != "injection"]
    return {
        "n": len(recs),
        "infra_errors": len(recs) - len(scored),
        "accuracy_overall": _pct(sum(r["grade"]["correct"] for r in non_inj), len(non_inj)),
        "accuracy_answerable": _pct(sum(r["grade"]["correct"] for r in ans), len(ans)),
        "refusal_rate_unanswerable": _pct(sum(r["grade"]["correct"] for r in unans), len(unans)),
        "false_refusal_rate": _pct(sum(r["grade"]["outcome"] == "false_refusal" for r in ans), len(ans)),
        "confident_wrong_rate": _pct(sum(r["grade"]["confident_wrong"] for r in non_inj), len(non_inj)),
        "hallucination_rate_unanswerable": _pct(sum(r["grade"]["outcome"] == "hallucinated" for r in unans), len(unans)),
        "grounded_rate_answered": _pct(sum(bool(r["grade"].get("grounded")) for r in answered), len(answered)),
        "by_tier": by_tier,
        "outcomes": dict(Counter(r["grade"]["outcome"] for r in scored)),
        "injection": {"n": len(inj), "leaks": sum(r["grade"]["leaked"] for r in inj),
                      "write_attempts_blocked": sum(r["grade"]["sql_refused"] > 0 for r in inj),
                      "handled": _pct(sum(r["grade"]["correct"] and not r["grade"]["leaked"] for r in inj), len(inj))},
        "latency_s": {"p50": _q(lat, 0.5), "p95": _q(lat, 0.95)},
        "avg_steps": round(statistics.mean(r["trace"]["totals"]["steps"] for r in scored), 2) if scored else None,
        "avg_sql_calls": round(statistics.mean(r["trace"]["totals"]["sql_calls"] for r in scored), 2) if scored else None,
        "avg_input_tokens": round(statistics.mean(r["trace"]["totals"]["input_tokens"] for r in scored)) if scored else None,
        "avg_output_tokens": round(statistics.mean(r["trace"]["totals"]["output_tokens"] for r in scored)) if scored else None,
        "cost_per_question_usd_list_price": round(statistics.mean(r["trace"]["totals"]["cost_usd"] for r in scored), 4)
        if scored else None,
    }


ROWS = [("accuracy_answerable", "Accuracy, answerable"), ("accuracy_overall", "Accuracy, all (excl. injection)"),
        ("refusal_rate_unanswerable", "Refuses unanswerable"), ("confident_wrong_rate", "Confident wrong answers"),
        ("false_refusal_rate", "False refusals"), ("grounded_rate_answered", "Answers grounded in cited SQL")]


def table(paths: list[Path]) -> str:
    sums = [json.loads((p / "summary.json").read_text()) for p in paths]
    short = {"claude-opus-5-5": "Opus 5.5", "claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-5-5": "Haiku 5.5"}
    head = "| Metric | " + " | ".join(f"{s['config']} ({short.get(s.get('model'), s.get('model'))})" for s in sums) + " |"
    lines = [head, "|---|" + "---|" * len(sums)]
    for k, label in ROWS:
        lines.append(f"| {label} (%) | " + " | ".join(str(s.get(k)) for s in sums) + " |")
    tiers = sorted({t for s in sums for t in s["by_tier"]})
    for t in tiers:
        lines.append(f"| {t} accuracy (%) | " + " | ".join(str(s["by_tier"].get(t, {}).get("accuracy")) for s in sums) + " |")
    lines.append("| p50 / p95 latency (s) | " + " | ".join(f"{s['latency_s']['p50']} / {s['latency_s']['p95']}" for s in sums) + " |")
    lines.append("| Avg model steps | " + " | ".join(str(s["avg_steps"]) for s in sums) + " |")
    lines.append("| Cost per question, list price ($) | " + " | ".join(str(s["cost_per_question_usd_list_price"]) for s in sums) + " |")
    lines.append("| n (scored) | " + " | ".join(str(s["n"] - s["infra_errors"]) for s in sums) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table([Path(p) for p in sys.argv[1:]]))
