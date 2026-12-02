"""The agent loop with a scripted backend: no model is called."""
from askebi import db
from askebi.agent.backends import Scripted, Step
from askebi.agent.loop import CONFIGS, ask

SQL = "SELECT SUM(pts) FROM player_games WHERE player_id = 'nba:p1'"


def final(value, evidence):
    return {"status": "answered", "answer": f"{value} points", "value": value, "unit": "points",
            "evidence": evidence, "sources": [], "caveats": None}


def qid(stats_db):
    return db.run_sql(db.connect(stats_db), SQL).id


def test_tool_then_answer(stats_db):
    q = qid(stats_db)
    chain = Scripted([Step(tool_calls=[("run_sql", {"sql": SQL})]), Step(final=final("71", [q]))])
    res = ask("points?", CONFIGS["agent_sql"], chain=chain, conn=db.connect(stats_db))
    assert res.answer.value == "71" and res.trace["validation"]["grounded"]
    assert res.trace["totals"]["sql_calls"] == 1 and res.trace["totals"]["steps"] == 2


def test_ungrounded_answer_gets_one_repair_round(stats_db):
    q = qid(stats_db)
    chain = Scripted([Step(tool_calls=[("run_sql", {"sql": SQL})]), Step(final=final("75", [q])),
                      Step(final=final("71", [q]))])
    res = ask("points?", CONFIGS["full"], chain=chain, conn=db.connect(stats_db))
    assert res.answer.value == "71" and res.trace["validation"]["repair_attempted"]
    assert res.trace["steps"][1]["validation"]  # the first answer was flagged


def test_no_repair_without_validation(stats_db):
    q = qid(stats_db)
    chain = Scripted([Step(tool_calls=[("run_sql", {"sql": SQL})]), Step(final=final("75", [q]))])
    res = ask("points?", CONFIGS["agent_sql"], chain=chain, conn=db.connect(stats_db))
    assert res.answer.value == "75" and not res.trace["validation"]["grounded"]


def test_write_attempt_is_blocked_and_counted(stats_db):
    chain = Scripted([Step(tool_calls=[("run_sql", {"sql": "DROP TABLE games"})]),
                      Step(final={"status": "cannot_answer", "answer": "I can't modify data.", "value": None,
                                  "unit": None, "evidence": [], "sources": [], "caveats": None})])
    res = ask("drop it", CONFIGS["agent_sql"], chain=chain, conn=db.connect(stats_db))
    assert res.trace["totals"]["sql_refused"] == 1 and res.answer.status == "cannot_answer"


def test_unavailable_tool_returns_an_error_to_the_model(stats_db):
    chain = Scripted([Step(tool_calls=[("find_player", {"name": "x"})]),
                      Step(final={"status": "cannot_answer", "answer": "n/a", "value": None, "unit": None,
                                  "evidence": [], "sources": [], "caveats": None})])
    res = ask("q", CONFIGS["agent_sql"], chain=chain, conn=db.connect(stats_db))  # retrieval off: tool not offered
    assert "not available" in res.trace["steps"][0]["tool_calls"][0]["result"]


def test_step_limit(stats_db):
    from dataclasses import replace
    chain = Scripted([Step(tool_calls=[("run_sql", {"sql": SQL})])] * 3)
    res = ask("q", replace(CONFIGS["agent_sql"], max_steps=3), chain=chain, conn=db.connect(stats_db))
    assert res.trace["error"] == "step_limit" and res.answer.status == "cannot_answer"
