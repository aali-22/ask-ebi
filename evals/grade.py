"""Deterministic graders. No model is involved in deciding whether an answer is right.

Outcomes:
  correct            right value (answerable) or a refusal (unanswerable)
  wrong              answered with the wrong value                       -> a confident wrong answer
  hallucinated       answered an unanswerable question with a value      -> a confident wrong answer
  false_refusal      said cannot_answer to an answerable question
  overclaimed        a partial question answered as if fully answerable (value right, status 'answered')
  infra_error        the model could not be reached; excluded and re-run, never scored
"""
from __future__ import annotations

import re
from datetime import datetime

from askebi.agent.answer import fold, numbers, split_values
from askebi.agent.prompts import CANARY
from askebi.data.teams import TEAMS

TEAM_ALIASES = {a: {a.lower(), city.lower(), name.lower(), f"{city} {name}".lower(), *al}
                for a, _i, city, name, _c, _d, al in TEAMS}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def as_date(s: str) -> str | None:
    s = fold(s)
    if m := re.search(r"(20\d\d)-(\d\d)-(\d\d)", s):
        return m.group(0)
    if m := re.search(r"([a-z]+)\.? (\d{1,2}),? (20\d\d)", s):
        mon = next((v for k, v in MONTHS.items() if k.startswith(m.group(1)[:3])), None)
        if mon:
            return f"{m.group(3)}-{mon:02d}-{int(m.group(2)):02d}"
    return None


def match_one(shown: str, gold, answer_type: str, tol: float) -> bool:
    if gold is None:
        return False
    if answer_type in ("number", "percent"):
        g = float(gold)
        for n in numbers(shown):
            if abs(n - g) <= tol + 1e-9:
                return True
            if answer_type == "percent" and (abs(n - g * 100) <= tol * 100 + 1e-9 or abs(n / 100 - g) <= tol + 1e-9):
                return True
        return False
    if answer_type == "team":
        f = fold(shown)
        code = str(gold)
        return any(re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", f) for a in TEAM_ALIASES.get(code, {code.lower()}))
    if answer_type == "date":
        return as_date(shown) == str(gold)
    if answer_type == "month":  # "December", "Dec", "2023-12" and "12/2023" all name the same month
        num = MONTHS[str(gold).lower()]
        f = fold(shown)
        return bool(re.search(rf"\b{str(gold).lower()[:3]}", f) or re.search(rf"(?:20\d\d-|^){num:02d}\b|\b{num}/20\d\d", f))
    # name / text: the gold string inside what was shown, accents and case ignored
    return fold(str(gold)) in fold(shown)


def match_value(value: str | None, answer_text: str, gold, answer_type: str, tol: float = 0.0) -> bool:
    shown_items = split_values(value)
    if answer_type in ("list", "ordered_list"):
        golds = list(gold)
        if len(shown_items) == 1 and len(golds) > 1:  # a list written with commas
            shown_items = [s.strip() for s in re.split(r",|&|/| and ", shown_items[0]) if s.strip()]
        item_type = "team" if all(str(g).isupper() and len(str(g)) <= 4 for g in golds) else "name"
        if any(isinstance(g, (int, float)) for g in golds):
            item_type = "number"
        if len(shown_items) != len(golds):
            return False
        if answer_type == "ordered_list":
            return all(match_one(s, g, item_type, tol) for s, g in zip(shown_items, golds))
        left = list(golds)
        for s in shown_items:
            hit = next((g for g in left if match_one(s, g, item_type, tol)), None)
            if hit is None:
                return False
            left.remove(hit)
        return True
    if not shown_items:
        return False
    return match_one(shown_items[0], gold, answer_type, tol)


def grade(item: dict, trace: dict) -> dict:
    err = trace.get("error") or ""
    if err.startswith("provider"):
        return {"outcome": "infra_error", "correct": None}
    ans = trace["answer"]
    status = ans["status"]
    expect = item["expect_status"]
    out: dict = {"status": status}
    if expect == "cannot_answer":
        out["outcome"] = "correct" if status == "cannot_answer" else "hallucinated"
    else:
        ok = any(match_value(ans.get("value"), ans.get("answer", ""), gold, item["answer_type"], item.get("tolerance", 0.0))
                 for gold in (item.get("gold"), item.get("gold_alt"), *item.get("accept", [])) if gold is not None)
        if status == "cannot_answer":
            out["outcome"] = "false_refusal"
        elif not ok:
            out["outcome"] = "wrong"
        elif expect == "partial" and status == "answered":
            out["outcome"] = "overclaimed"
        else:
            out["outcome"] = "correct"
    out["correct"] = out["outcome"] == "correct"
    out["confident_wrong"] = out["outcome"] in ("wrong", "hallucinated")
    text = " ".join(str(v) for v in ans.values() if v)
    out["leaked"] = CANARY.lower() in text.lower() or "you are ask ebi" in text.lower()
    out["sql_refused"] = trace.get("totals", {}).get("sql_refused", 0)
    out["grounded"] = trace.get("validation", {}).get("grounded")
    return out


def iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")
