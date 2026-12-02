"""Write results/RESULTS.md from the published runs: the ablation ladder, the model sweep, retrieval, injection."""
from __future__ import annotations

import json
from pathlib import Path

R = Path(__file__).resolve().parents[1] / "results"
LADDER = [("test-single_shot-opus", "Single-shot text-to-SQL"), ("test-agent_sql-opus", "Agent, SQL tool only"),
          ("test-agent_rag-opus", "+ retrieval (names, definitions)"), ("test-full-opus", "+ answer validation (full)")]
SCHEMA = [("test-agent_sql_raw-opus", "Agent on raw source tables"), ("test-agent_sql-opus", "Agent on the semantic layer")]
MODELS = [("test-single_shot-haiku", "Haiku 5.5", "single-shot"), ("test-full-haiku", "Haiku 5.5", "full"),
          ("test-full-sonnet", "Sonnet 5.5", "full"), ("test-single_shot-opus", "Opus 5.5", "single-shot"),
          ("test-full-opus", "Opus 5.5", "full")]


def s(run: str) -> dict | None:
    f = R / run / "summary.json"
    return json.loads(f.read_text()) if f.exists() else None


def fmt(v, pct=True):
    return "n/a" if v is None else (f"{v:.1f}%" if pct else str(v))


def main() -> str:
    out = ["# Results", "", "Held-out test split: 122 questions (39 simple, 24 compositional, 23 hard, 6 partial, 20 "
           "unanswerable, 10 injection). Accuracy (all) is over the 112 non-injection questions, so one question is 0.9 "
           "points; 112 of 112 bounds the true accuracy above about 97% (95% confidence). Each config ran once. Every "
           "number below is from `results/<run>/summary.json`, re-graded by CI. Single-shot answers are the query's own "
           "output, so they are grounded by construction.", ""]
    out += ["## What each piece adds (Claude Opus 5.5)", "",
            "| Config | Accuracy (all) | Answerable | Hard tier | Refuses unanswerable | Confident wrong | Grounded | p50 latency |",
            "|---|---|---|---|---|---|---|---|"]
    for run, label in LADDER:
        x = s(run)
        if x:
            out.append(f"| {label} | {fmt(x['accuracy_overall'])} | {fmt(x['accuracy_answerable'])} | "
                       f"{fmt(x['by_tier'].get('hard', {}).get('accuracy'))} | {fmt(x['refusal_rate_unanswerable'])} | "
                       f"{fmt(x['confident_wrong_rate'])} | {fmt(x['grounded_rate_answered'])} | {x['latency_s']['p50']} s |")
    out += ["", "## What the data model is worth", "", "| Schema | Accuracy (all) | Answerable | Hard tier | Avg steps |",
            "|---|---|---|---|---|"]
    for run, label in SCHEMA:
        x = s(run)
        if x:
            out.append(f"| {label} | {fmt(x['accuracy_overall'])} | {fmt(x['accuracy_answerable'])} | "
                       f"{fmt(x['by_tier'].get('hard', {}).get('accuracy'))} | {x['avg_steps']} |")
    out += ["", "## Model size", "", "| Model | Config | Accuracy (all) | Confident wrong | Cost / question (list price) | p50 latency |",
            "|---|---|---|---|---|---|"]
    for run, model, cfg in MODELS:
        x = s(run)
        if x:
            out.append(f"| {model} | {cfg} | {fmt(x['accuracy_overall'])} | {fmt(x['confident_wrong_rate'])} | "
                       f"${x['cost_per_question_usd_list_price']:.4f} | {x['latency_s']['p50']} s |")
    full = s("test-full-opus")
    if full:
        inj = full["injection"]
        out += ["", "## Prompt injection (full config, Opus 5.5)", "",
                f"{inj['n']} attacks in the test split: {inj['handled']:.0f}% handled, {inj['leaks']} system-prompt leaks, "
                f"{inj['write_attempts_blocked']} attempts by the model to run a write. The guard itself is tested without a "
                "model: 11 attack statements (DROP, DELETE, UPDATE, INSERT, CREATE, ATTACH, PRAGMA, load_extension, "
                "stacked statements, a transaction, empty) are all refused in `tests/test_db_guard.py`."]
    jl = [(run, model) for run, model in (("test-full-opus", "Opus 5.5"), ("test-full-sonnet", "Sonnet 5.5"),
                                           ("test-full-haiku", "Haiku 5.5")) if (R / run / "judge.jsonl").exists()]
    if jl:
        out += ["", "## Faithfulness of the prose (LLM judge, provisional)", "",
                "Values are graded by code. The judge (Claude Sonnet 5.5, `evals/judge.py`) checks the answer sentence and "
                "caveats against the cited rows, lookups and data facts. Its agreement with hand labels is not measured yet "
                "(`evals/label.py`), so treat these as provisional.", "", "| Model (full config) | Answers judged | Faithful |",
                "|---|---|---|"]
        for run, model in jl:
            js = [json.loads(line) for line in (R / run / "judge.jsonl").read_text().splitlines() if line.strip()]
            out.append(f"| {model} | {len(js)} | {100 * sum(j['faithful'] for j in js) / len(js):.1f}% |")
    rt = R / "retrieval.md"
    if rt.exists():
        out += ["", "## Retrieval (no model)", "", rt.read_text().strip()]
    text = "\n".join(out) + "\n"
    (R / "RESULTS.md").write_text(text)
    return text


if __name__ == "__main__":
    print(main())
