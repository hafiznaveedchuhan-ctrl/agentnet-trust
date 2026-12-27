"""Human control panel. Run:  uvicorn agentnet.server:app --port 8000
Open http://localhost:8000 to see every agent, every action and its reason,
pause any agent or the whole network, and run the team task or each attack."""
from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .network import Rejected
from .world import World

app = FastAPI(title="AgentNet control panel")
STATE = {"world": None, "console": []}


def world() -> World:
    if STATE["world"] is None:
        STATE["world"] = World(say=lambda *a: None)
    return STATE["world"]


def capture(fn):
    buf = io.StringIO()
    w = world()
    say = lambda *a: print(*a, file=buf)
    w.say = say
    for ag in w.directory.values():
        ag.say = say
    try:
        with redirect_stdout(buf):
            fn(w, say)
    except Rejected as e:
        print(f"stopped: {e}", file=buf)
    STATE["console"] = buf.getvalue().splitlines()
    return {"console": STATE["console"]}


class Why(BaseModel):
    by: str = "operator"
    reason: str


@app.get("/", response_class=HTMLResponse)
def index():
    return (Path(__file__).parent / "dashboard.html").read_text()


@app.get("/api/state")
def state():
    world().net.expire()          # deadlines are enforced even while nobody is acting
    s = world().net.snapshot()
    s["console"] = STATE["console"]
    return s


@app.post("/api/reset")
def reset():
    STATE["world"], STATE["console"] = None, []
    world()
    return {"ok": True}


@app.post("/api/run/{what}")
def run(what: str):
    from attacks import bad_work, fake_reviews, impersonation
    runs = {
        "team": lambda w, say: w.team_task(),
        "impersonation": lambda w, say: impersonation.run(say=say, world=w),
        "fake_reviews": lambda w, say: fake_reviews.run(say=say, world=w),
        "bad_work": lambda w, say: bad_work.run(say=say, world=w),
    }
    if what not in runs:
        raise HTTPException(404, "unknown run")
    return capture(runs[what])


@app.post("/api/agents/{agent_id}/pause")
def pause(agent_id: str, why: Why):
    world().net.pause(agent_id, why.by, why.reason)
    return {"ok": True}


@app.post("/api/agents/{agent_id}/resume")
def resume(agent_id: str, why: Why):
    world().net.resume(agent_id, why.by, why.reason)
    return {"ok": True}


@app.post("/api/pause_all")
def pause_all(why: Why):
    world().net.pause_all(why.by, why.reason)
    return {"ok": True}


@app.post("/api/resume_all")
def resume_all(why: Why):
    world().net.resume_all(why.by, why.reason)
    return {"ok": True}


@app.get("/api/agents/{agent_id}/history")
def history(agent_id: str):
    return world().net.log.for_actor(agent_id)


@app.post("/api/tamper/{seq}")
def tamper(seq: int):
    """Demo only: edit one past log entry to show the chain catches it."""
    ev = world().net.log.events[seq]
    ev.reason = "EDITED: " + ev.reason
    return {"verify": world().net.log.verify()}
