"""The agent loop: model step -> tools -> model step ... -> answer -> grounding check (-> one repair round).

Configs make the ablation ladder the eval reports:
  single_shot   one call writes one SQL query; its first column is the answer (classic text-to-SQL baseline)
  agent_sql     multi-step agent with run_sql only (sees errors and results, can retry)
  agent_rag     + retrieval tools: knowledge-base search and hybrid player/team resolution
  full          + answer validation: an ungrounded or uncited value is sent back once for repair
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from pydantic import ValidationError

from askebi import config, db, tools
from askebi.agent import prompts
from askebi.agent.answer import Answer, normalize, split_values, validate
from askebi.agent.backends import Chain, ProviderUnavailable, Step


@dataclass
class AgentConfig:
    name: str = "full"
    mode: str = "agent"          # agent | single_shot
    retrieval: bool = True
    validate: bool = True
    prompt: str = "v1"
    model: str = config.MODEL
    effort: str = "medium"
    max_steps: int = config.MAX_STEPS
    db: str = "stats"            # stats (curated semantic layer) | raw (source tables, for the ablation)
    providers: list[str] = field(default_factory=lambda: list(config.PROVIDERS))


CONFIGS = {
    "single_shot": AgentConfig(name="single_shot", mode="single_shot", retrieval=False, validate=False),
    "agent_sql": AgentConfig(name="agent_sql", retrieval=False, validate=False),
    "agent_rag": AgentConfig(name="agent_rag", retrieval=True, validate=False),
    "full": AgentConfig(name="full", retrieval=True, validate=True),
    "agent_sql_raw": AgentConfig(name="agent_sql_raw", retrieval=False, validate=False, db="raw"),
}


@dataclass
class RunResult:
    answer: Answer
    trace: dict


def _tool_record(tc: tools.ToolCall) -> dict:
    return {"name": tc.name, "args": tc.args, "result": tc.text[:3000], "error": tc.error,
            "elapsed_ms": tc.elapsed_ms, "sql_id": tc.sql_id}


def _usage_dict(s: Step) -> dict:
    return asdict(s.usage)


def _single_shot(question: str, cfg: AgentConfig, chain, ctx: tools.ToolContext, trace: dict) -> Answer:
    schema = {"type": "object", "properties": {"sql": {"type": ["string", "null"]}},
              "required": ["sql"], "additionalProperties": False}
    out, usage, provider = chain.complete(prompts.single_shot_prompt(), f"QUESTION: {question}", schema)
    step = {"n": 1, "provider": provider, "usage": asdict(usage), "tool_calls": [], "final": None}
    trace["steps"].append(step)
    sql = out.get("sql")
    if not sql:
        return Answer(status="cannot_answer", answer="The database cannot answer this question.")
    tc = tools.call(ctx, "run_sql", {"sql": sql})
    step["tool_calls"].append(_tool_record(tc))
    r = ctx.sql_results[tc.sql_id]
    if r.error or not r.rows:
        return Answer(status="cannot_answer", answer=f"The query returned no answer ({r.error or 'no rows'}).",
                      evidence=[r.id])
    firsts = ["" if row[0] is None else (f"{row[0]:.4g}" if isinstance(row[0], float) else str(row[0]))
              for row in r.rows]
    value = firsts[0] if len(firsts) == 1 else "; ".join(firsts[:20])
    return Answer(status="answered", answer=value, value=value, evidence=[r.id])


def ask(question: str, cfg: AgentConfig | None = None, chain=None, conn=None) -> RunResult:
    cfg = cfg or CONFIGS["full"]
    own_conn = conn is None
    if own_conn:
        from askebi.data.raw import RAW_DB
        conn = db.connect(RAW_DB if cfg.db == "raw" else None)
    ctx = tools.ToolContext(conn=conn, retrieval=cfg.retrieval)
    trace: dict = {"question": question, "config": asdict(cfg), "steps": [], "error": None,
                   "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    t0 = time.perf_counter()
    answer: Answer | None = None
    issues: list[str] = []
    repaired = False
    try:
        chain = chain or Chain(cfg.providers, model=cfg.model, effort=cfg.effort)
        if cfg.mode == "single_shot":
            answer = _single_shot(question, cfg, chain, ctx, trace)
        else:
            session = chain.start(prompts.system_prompt(cfg.prompt, cfg.retrieval, raw=cfg.db == "raw"), question,
                                  ctx.available())
            results, note = None, None
            for n in range(1, cfg.max_steps + 1):
                if n == cfg.max_steps:
                    note = ((note or "") + " This is your last step: give your final answer now, no tool calls.").strip()
                s = session.step(results, note)
                note, results = None, None
                rec = {"n": n, "provider": s.provider, "usage": _usage_dict(s), "tool_calls": [], "final": s.final}
                trace["steps"].append(rec)
                if s.error:
                    trace["error"] = s.error
                    break
                if s.final is not None:
                    try:
                        cand = normalize(Answer.model_validate(s.final))
                    except ValidationError as e:
                        note = f"Your answer did not match the schema: {e.errors()[:2]}"
                        continue
                    issues = validate(cand, ctx.sql_results)
                    rec["validation"] = issues
                    if issues and cfg.validate and not repaired and n < cfg.max_steps:
                        repaired = True
                        note = ("VALIDATION FAILED: " + "; ".join(issues) + ". Fix it: run the SQL that computes the "
                                "value and cite its query id, or set status to partial or cannot_answer.")
                        answer = cand  # kept if the repair round fails
                        continue
                    answer = cand
                    break
                if s.tool_calls:
                    results = [tools.call(ctx, name, args) for name, args in s.tool_calls]
                    rec["tool_calls"] = [_tool_record(tc) for tc in results]
                else:
                    note = "Call a tool or give your final answer."
            if answer is None and not trace["error"]:
                trace["error"] = "step_limit"
    except ProviderUnavailable as e:
        trace["error"] = f"provider: {e}"
    if answer is None:
        answer = Answer(status="cannot_answer", answer="No answer was produced.", caveats=trace["error"])
    final_issues = validate(answer, ctx.sql_results)
    steps = trace["steps"]
    trace.update(
        answer=answer.model_dump(),
        validation={"issues": final_issues, "repair_attempted": repaired, "grounded": not final_issues},
        values=split_values(answer.value),
        totals={"steps": len(steps), "tool_calls": sum(len(s["tool_calls"]) for s in steps),
                "sql_calls": sum(1 for s in steps for t in s["tool_calls"] if t["name"] == "run_sql"),
                "sql_refused": sum(1 for r in ctx.sql_results.values() if r.refused),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "input_tokens": sum(s["usage"]["input_tokens"] for s in steps),
                "output_tokens": sum(s["usage"]["output_tokens"] for s in steps),
                "cost_usd": round(sum(s["usage"]["cost_usd"] for s in steps), 5)},
        sql={qid: {"sql": r.sql, "columns": r.columns, "rows": r.rows[:50], "error": r.error, "refused": r.refused}
             for qid, r in ctx.sql_results.items()},
    )
    if own_conn:
        conn.close()
    return RunResult(answer=answer, trace=trace)
