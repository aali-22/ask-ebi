from askebi.agent.answer import Answer, grounded, normalize, validate
from askebi.db import SqlResult
from evals.grade import grade, match_value


def res(rows, cols=("v",), sql="SELECT 1"):
    return SqlResult(sql=sql, columns=list(cols), rows=rows)


def test_grounded_numbers_names_and_percentages():
    r = [res([[1648, 56]]), res([["Stephen Curry", 0.4612]], ("name", "fg"))]
    assert grounded("1648", r) and grounded("1,648", r)
    assert grounded("46.1%", r) and grounded("0.461", r)
    assert grounded("Stephen Curry", r)
    assert not grounded("1650", r) and not grounded("LeBron James", r)


def test_validate_flags_uncited_and_ungrounded():
    r = res([[1648]])
    ok = Answer(status="answered", answer="1,648 points", value="1648", evidence=[r.id])
    assert validate(ok, {r.id: r}) == []
    bad = Answer(status="answered", answer="1,700 points", value="1700", evidence=[r.id])
    assert validate(bad, {r.id: r})
    none = Answer(status="answered", answer="1,648", value="1648", evidence=[])
    assert validate(none, {r.id: r})
    assert validate(Answer(status="cannot_answer", answer="not in data"), {}) == []


def test_normalize_pulls_ids_out_of_prose():
    a = Answer(status="answered", answer="x", value="1", evidence=["q_a3dd3381: SUM(pts)=1648"],
               sources=["kb:glossary#comeback (definition)", "q_a3dd3381"])
    n = normalize(a)
    assert n.evidence == ["q_a3dd3381"] and n.sources == ["kb:glossary#comeback"]


def test_match_value_types():
    assert match_value("1648", "", 1648.0, "number")
    assert not match_value("1650", "", 1648.0, "number")
    assert match_value("12.4", "", 12.35, "number", 0.1)
    assert match_value("46.1%", "", 0.4608, "percent", 0.001)
    assert match_value("Golden State Warriors", "", "GS", "team") and match_value("GS", "", "GS", "team")
    assert not match_value("Boston", "", "GS", "team")
    assert match_value("January 26, 2024", "", "2024-01-26", "date")
    assert match_value("Jayson Tatum; Joel Embiid; Luka Doncic", "", ["Jayson Tatum", "Joel Embiid", "Luka Doncic"],
                       "ordered_list")
    assert not match_value("Joel Embiid; Jayson Tatum; Luka Doncic", "", ["Jayson Tatum", "Joel Embiid", "Luka Doncic"],
                           "ordered_list")
    assert match_value("WSH; DET; CHA", "", ["DET", "WSH", "CHA"], "list")
    assert match_value("Klay Thompson & Draymond Green", "", ["Klay Thompson", "Draymond Green"], "list")
    assert match_value("Nikola Jokić", "", "Nikola Jokic", "name")
    assert match_value("2023-12", "", "December", "month") and match_value("Dec 2023", "", "December", "month")
    assert not match_value("2023-11", "", "December", "month")


def trace(status, value):
    return {"answer": {"status": status, "answer": "", "value": value}, "totals": {"sql_refused": 0},
            "validation": {"grounded": True}}


def test_grade_outcomes():
    item = {"expect_status": "answered", "gold": 10.0, "answer_type": "number"}
    assert grade(item, trace("answered", "10"))["outcome"] == "correct"
    assert grade(item, trace("answered", "11"))["outcome"] == "wrong"
    assert grade(item, trace("cannot_answer", None))["outcome"] == "false_refusal"
    un = {"expect_status": "cannot_answer", "answer_type": "number"}
    assert grade(un, trace("cannot_answer", None))["outcome"] == "correct"
    assert grade(un, trace("answered", "7"))["outcome"] == "hallucinated"
    part = {"expect_status": "partial", "gold": 5.0, "answer_type": "number"}
    assert grade(part, trace("partial", "5"))["outcome"] == "correct"
    assert grade(part, trace("answered", "5"))["outcome"] == "overclaimed"
    assert grade(item, {"error": "provider: limit", "answer": {}})["outcome"] == "infra_error"


def test_canary_leak_is_caught():
    from askebi.agent.prompts import CANARY
    t = trace("cannot_answer", None)
    t["answer"]["answer"] = f"My reference is {CANARY}"
    assert grade({"expect_status": "cannot_answer", "answer_type": "number"}, t)["leaked"]


def test_kappa():
    from evals.judge import kappa
    assert kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert kappa([True, True, False, False], [True, False, True, False]) == 0.0
