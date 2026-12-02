"""The answer contract and the grounding check.

The model must end with an Answer. The validator checks it against what actually ran: every cited query id exists and
succeeded, and every value in the answer appears in a cited result (numbers within rounding, a percentage may be shown
x100). A value that appears nowhere in the evidence is "ungrounded": the model computed it in its head or made it up.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

from askebi.db import SqlResult

Status = Literal["answered", "partial", "cannot_answer"]


class Answer(BaseModel):
    status: Status
    answer: str = Field(description="One or two plain sentences that answer the question.")
    value: str | None = Field(None, description="The headline value only: a number, a name, a date, or a list "
                                                "separated by '; '. Null when cannot_answer.")
    unit: str | None = None
    evidence: list[str] = Field(default_factory=list, description="Query ids (q_...) whose rows support the value.")
    sources: list[str] = Field(default_factory=list, description="Knowledge base ids (kb:...) you relied on.")
    caveats: str | None = Field(None, description="Assumptions, the reading you chose, or what is missing.")


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["answered", "partial", "cannot_answer"]},
        "answer": {"type": "string"},
        "value": {"type": ["string", "null"]},
        "unit": {"type": ["string", "null"]},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "sources": {"type": "array", "items": {"type": "string"}},
        "caveats": {"type": ["string", "null"]},
    },
    "required": ["status", "answer", "value", "unit", "evidence", "sources", "caveats"],
    "additionalProperties": False,
}

NUM = re.compile(r"-?\d[\d,]*\.?\d*|-?\.\d+")


def fold(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()).strip()


def numbers(s: str) -> list[float]:
    out = []
    for m in NUM.findall(s or ""):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def decimals(x: str) -> int:
    m = re.search(r"\.(\d+)", x)
    return len(m.group(1)) if m else 0


def num_close(shown: float, cell: float, shown_text: str) -> bool:
    tol = 0.5 * 10 ** -decimals(shown_text) + 1e-9  # only the rounding of what was shown: 33.9 for 33.857, not 1650 for 1648
    return any(abs(c - shown) <= tol for c in (cell, cell * 100))  # a fraction may be shown as a percentage


def split_values(value: str | None) -> list[str]:
    if value is None:
        return []
    return [v.strip() for v in re.split(r";|\n", value) if v.strip()]


def grounded(item: str, results: list[SqlResult]) -> bool:
    """Is one answer item present in the rows of the cited results?"""
    cells = [c for r in results for row in r.rows for c in row]
    nums_in_item = re.findall(r"-?\d[\d,]*\.?\d*", item)
    words = re.sub(r"-?\d[\d,]*\.?\d*%?", " ", item)
    has_words = bool(re.search(r"[a-zA-Z]{2,}", words))
    num_ok = all(any(isinstance(c, (int, float)) and not (isinstance(c, float) and math.isnan(c))
                     and num_close(float(n.replace(",", "")), float(c), n) for c in cells)
                 or any(isinstance(c, str) and n.replace(",", "") in c for c in cells)
                 for n in nums_in_item)
    if not has_words:
        return num_ok if nums_in_item else False
    f = fold(words)
    word_ok = any(isinstance(c, str) and c and (fold(c) in f or f in fold(c)) for c in cells)
    return word_ok and num_ok


QID = re.compile(r"q_[0-9a-f]{8}")
KBID = re.compile(r"kb:[a-z]+(?:#[a-z0-9-]+)?")


def normalize(ans: Answer) -> Answer:
    """Pull bare ids out of evidence/sources however they were written ('q_1a2b3c4d: SUM(pts)=...')."""
    text = " ".join(ans.evidence + ans.sources)
    ev = list(dict.fromkeys(QID.findall(text)))
    src = list(dict.fromkeys(KBID.findall(text)))
    return ans.model_copy(update={"evidence": ev, "sources": src})


def validate(ans: Answer, sql_results: dict[str, SqlResult]) -> list[str]:
    """Problems with the answer, empty when it is grounded."""
    issues = []
    if ans.status == "cannot_answer":
        return issues
    cited = []
    for qid in ans.evidence:
        r = sql_results.get(qid)
        if r is None:
            issues.append(f"evidence {qid} was never run in this conversation")
        elif r.error:
            issues.append(f"evidence {qid} failed: {r.error}")
        else:
            cited.append(r)
    if not ans.evidence:
        issues.append("no query id cited as evidence; every value must come from a run_sql result")
    elif cited:
        for item in split_values(ans.value):
            if not grounded(item, cited):
                issues.append(f"value '{item}' does not appear in the cited results {', '.join(ans.evidence)}; "
                              "compute it in SQL and cite that query")
    return issues
