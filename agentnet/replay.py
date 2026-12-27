"""Stateless runs for the hosted demo.

A serverless host may answer each request from a fresh process, so the live
page never relies on memory between clicks. It sends the full list of steps
the visitor has taken so far, and the server rebuilds a new network and plays
them again from the start. Every run is the real code, start to finish."""
from __future__ import annotations

import io
from contextlib import redirect_stdout

from .network import Rejected
from .world import World

RUNS = ("team", "impersonation", "fake_reviews", "bad_work")
MAX_STEPS = 25


def _agent(w: World, name: str) -> str:
    # the first agent registered under a name is the original; later ones are copies
    for a in w.net.agents.values():
        if a.name == name:
            return a.agent_id
    raise Rejected(f"no agent named {name}")


def _do(w: World, step: dict, say) -> None:
    from attacks import bad_work, fake_reviews, impersonation
    by, why = step.get("by") or "visitor", step.get("reason") or "no reason given"
    if "run" in step:
        what = step["run"]
        if what == "team":
            w.team_task()
        elif what == "impersonation":
            impersonation.run(say=say, world=w)
        elif what == "fake_reviews":
            fake_reviews.run(say=say, world=w)
        elif what == "bad_work":
            bad_work.run(say=say, world=w)
        else:
            raise ValueError(f"unknown run {what}")
    elif "pause" in step:
        w.net.pause(_agent(w, step["pause"]), by=by, reason=why)
        say(f"{by} stopped {step['pause']}: {why}")
    elif "resume" in step:
        w.net.resume(_agent(w, step["resume"]), by=by, reason=why)
        say(f"{by} resumed {step['resume']}: {why}")
    elif "pause_all" in step:
        w.net.pause_all(by=by, reason=why)
        say(f"{by} stopped the whole network: {why}")
    elif "resume_all" in step:
        w.net.resume_all(by=by, reason=why)
        say(f"{by} resumed the whole network: {why}")
    elif "tamper" in step:
        seq = int(step["tamper"])
        if 0 <= seq < len(w.net.log.events):
            w.net.log.events[seq].reason = "EDITED: " + w.net.log.events[seq].reason
            say(f"Someone edited audit event #{seq} in place.")
    else:
        raise ValueError("unknown step")


def replay(steps: list[dict]) -> dict:
    if len(steps) > MAX_STEPS:
        raise ValueError(f"at most {MAX_STEPS} steps; press Reset")
    buf = io.StringIO()
    say = lambda *a: print(*a, file=buf)
    w = World(say=say)
    for ag in w.directory.values():
        ag.say = say
    last_console: list[str] = []
    for step in steps:
        buf.seek(0)
        buf.truncate()
        try:
            with redirect_stdout(buf):
                _do(w, step, say)
        except Rejected as e:
            print(f"stopped: {e}", file=buf)
        last_console = buf.getvalue().splitlines()
    snap = w.net.snapshot()
    snap["console"] = last_console
    snap["steps"] = len(steps)
    return snap
