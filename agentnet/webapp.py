"""The hosted demo (Vercel). Same network code, no state kept between requests:
see agentnet/replay.py.   Local run:  uvicorn agentnet.webapp:app --port 8010"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .replay import replay

app = FastAPI(title="AgentNet live demo")
PAGE = Path(__file__).parent / "live.html"


class Steps(BaseModel):
    steps: list[dict] = []


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE.read_text(encoding="utf-8")


@app.post("/api/replay")
def run(s: Steps):
    try:
        return replay(s.steps)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/health")
def health():
    return {"ok": True}
