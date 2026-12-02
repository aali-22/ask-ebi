"""HTTP API and a one-page demo.

    uv run uvicorn askebi.api:app --port 8787

POST /ask {"question": "..."} -> the answer, its status, the SQL behind every cited number (with rows), and a trace
summary. GET /health for checks. Local runs use the Claude Code CLI backend; a hosted deploy sets
ASKEBI_PROVIDERS=anthropic and an API key.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from askebi import config, tracing
from askebi.agent.loop import CONFIGS, ask

app = FastAPI(title="Ask EBI", version="0.1.0")
_slots = asyncio.Semaphore(int(os.environ.get("ASKEBI_MAX_CONCURRENT", "4")))


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    config: str = "full"


@app.get("/health")
def health() -> dict:
    return {"ok": config.STATS_DB.exists() and config.INDEX_DB.exists(), "snapshot": config.SNAPSHOT_DATE,
            "model": config.MODEL, "providers": config.PROVIDERS}


@app.post("/ask")
async def ask_endpoint(body: AskIn) -> dict:
    if body.config not in CONFIGS:
        raise HTTPException(400, f"config must be one of {list(CONFIGS)}")
    async with _slots:
        res = await asyncio.to_thread(ask, body.question, CONFIGS[body.config])
    tr = res.trace
    tracing.export(tr)
    evidence = [{"id": qid, "sql": tr["sql"][qid]["sql"], "columns": tr["sql"][qid]["columns"],
                 "rows": tr["sql"][qid]["rows"][:20]} for qid in res.answer.evidence if qid in tr["sql"]]
    return {"answer": res.answer.model_dump(), "evidence": evidence, "grounded": tr["validation"]["grounded"],
            "totals": tr["totals"], "error": tr["error"]}


@app.get("/", response_class=HTMLResponse)
def page() -> str:
    return (Path(__file__).parent / "static" / "index.html").read_text()
