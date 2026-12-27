"""Human control panel. Run:  uvicorn agentnet.server:app --port 8000
Open http://localhost:8000 to see every agent, every action and its reason,
pause any agent or the whole network, and run the team task or each attack."""
from __future__ import annotations

import io
import os
import secrets
from contextlib import redirect_stdout
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .network import Rejected
from .world import World

app = FastAPI(title="AgentNet control panel")
STATE = {"world": None, "console": [], "sessions": {}}


class EmptyWorld:
    """Network with no built-in agents: agents join over HTTP from other processes."""
    def __init__(self):
        from .network import Network
        from . import work
        self.net = Network()
        self.net.checkers.update(work.CHECKERS)
        self.directory, self.say = {}, (lambda *a: None)


def world():
    if STATE["world"] is None:
        STATE["world"] = EmptyWorld() if os.environ.get("AGENTNET_EMPTY") else World(say=lambda *a: None)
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


# ------------------------------------------------------------------ agent API
# Agents in other processes use these. Registration gives back a session token;
# every later request must carry it, so the network knows which connection
# really sent a message even if the message claims to be someone else.

class OwnerIn(BaseModel):
    name: str
    public_key: str


class AgentIn(BaseModel):
    name: str
    public_key: str
    owner_id: str
    owner_sig: str
    capabilities: list[str]
    permissions: list[str]


class EnvelopeIn(BaseModel):
    sender: str
    kind: str
    body: dict
    nonce: str
    ts: float
    sig: str


class JobIn(BaseModel):
    by: str
    capability: str
    spec: dict
    reason: str


def _rej(fn):
    try:
        return fn()
    except Rejected as e:
        raise HTTPException(403, str(e))


@app.post("/api/owners")
def add_owner(o: OwnerIn):
    owner = world().net.register_owner_key(o.public_key, o.name)
    return {"owner_id": owner.owner_id}


@app.post("/api/agents")
def add_agent(a: AgentIn):
    prof = _rej(lambda: world().net.register_agent_signed(
        a.name, a.public_key, a.owner_id, a.owner_sig, a.capabilities, a.permissions))
    token = secrets.token_urlsafe(24)
    STATE["sessions"][token] = prof.agent_id
    return {"agent_id": prof.agent_id, "session": token}


@app.post("/api/submit")
def submit(env: EnvelopeIn, authorization: str = Header(default="")):
    from .identity import Envelope
    session = STATE["sessions"].get(authorization.removeprefix("Bearer ").strip())
    if session is None:
        raise HTTPException(401, "unknown session")
    e = Envelope(env.sender, env.kind, env.body, env.nonce, env.ts, env.sig)
    out = _rej(lambda: world().net.submit(e, session=session))
    if hasattr(out, "task_id"):
        t = out
        return {"task_id": t.task_id, "status": t.status, "check_report": t.check_report}
    return out


@app.get("/api/discover")
def discover(capability: str, requester: str | None = None, k: int = 5):
    return world().net.discover(capability, requester=requester, k=k)


@app.get("/api/tasks")
def tasks(offered_to: str | None = None, capability: str | None = None, status: str | None = None):
    out = []
    for t in world().net.tasks.values():
        if offered_to and (t.spec or {}).get("offered_to") != offered_to:
            continue
        if capability and t.capability != capability:
            continue
        if status and t.status != status:
            continue
        out.append({"task_id": t.task_id, "capability": t.capability, "status": t.status,
                    "spec": t.spec, "requester": t.requester, "worker": t.worker,
                    "result": t.result, "check_report": t.check_report})
    return out


@app.post("/api/jobs")
def post_job(j: JobIn):
    t = world().net.post_job(j.by, j.capability, j.spec, j.reason)
    return {"task_id": t.task_id}
