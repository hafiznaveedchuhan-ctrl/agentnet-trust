"""Run one agent as its own process that talks to the network over HTTP.

    AGENTNET_EMPTY=1 uvicorn agentnet.server:app --port 8000      # the network
    python -m agentnet.remote --role cleaner  --owner "Riverside Academy"
    python -m agentnet.remote --role analyst  --owner "Northfield Tutors"
    python -m agentnet.remote --role reporter --owner "Hilltop School"

Each process makes its own keys; the private key never leaves the process.
`python multiprocess_demo.py` starts all of this and posts a teacher's job.
"""
from __future__ import annotations

import argparse
import sys
import time

import httpx

from . import work
from .identity import Envelope, KeyPair, canonical

ROLES = {"cleaner": "clean_grades", "analyst": "analyze_grades", "reporter": "write_report"}
PERMS = ["review.post", "task.accept", "task.deliver", "task.post"]


class RemoteAgent:
    def __init__(self, server: str, name: str, role: str, owner: str, log=print):
        self.http, self.name, self.role, self.log = httpx.Client(base_url=server, timeout=30), name, role, log
        self.keys, owner_keys = KeyPair.generate("agt"), KeyPair.generate("own")
        owner_id = self.http.post("/api/owners", json={"name": owner, "public_key": owner_keys.public_b64}
                                  ).raise_for_status().json()["owner_id"]
        vouch = owner_keys.sign(canonical({"agent_key": self.keys.public_b64, "owner": owner_id}))
        r = self.http.post("/api/agents", json={
            "name": name, "public_key": self.keys.public_b64, "owner_id": owner_id, "owner_sig": vouch,
            "capabilities": [ROLES[role]], "permissions": PERMS}).raise_for_status().json()
        self.id, self.session = r["agent_id"], r["session"]
        self.log(f"[{name}] joined as {self.id} (owner {owner})")

    def send(self, kind: str, **body):
        env = Envelope(self.id, kind, body).signed_by(self.keys)
        r = self.http.post("/api/submit", headers={"Authorization": f"Bearer {self.session}"},
                           json=env.__dict__)
        if r.status_code != 200:
            raise RuntimeError(f"{kind} refused: {r.json().get('detail')}")
        return r.json()

    def tasks(self, **q):
        return self.http.get("/api/tasks", params=q).json()

    # --------------------------------------------------------------- worker
    def work_loop(self, once: bool = False):
        fn = work.clean_rows if self.role == "cleaner" else work.analyze
        while True:
            for t in self.tasks(offered_to=self.id, status="open"):
                self.send("task.accept", task_id=t["task_id"], capability_claim=t["capability"],
                          reason=f"{self.name} was picked by discovery for {t['capability']}")
                result = fn(t["spec"]["rows"])
                done = self.send("task.deliver", task_id=t["task_id"], result=result,
                                 reason=f"{self.name} finished {t['capability']}")
                self.log(f"[{self.name}] delivered {t['task_id']}: {done['status']}")
            if once:
                return
            time.sleep(0.5)

    # ------------------------------------------------------------- reporter
    def wait(self, task_id: str, timeout: float = 60):
        end = time.time() + timeout
        while time.time() < end:
            t = next(x for x in self.tasks() if x["task_id"] == task_id)
            if t["status"] in ("verified", "failed", "cancelled"):
                return t
            time.sleep(0.3)
        raise TimeoutError(task_id)

    def delegate(self, capability: str, rows: list, why: str):
        tried = set()
        while True:
            ranked = [r for r in self.http.get("/api/discover", params={
                "capability": capability, "requester": self.id, "k": 10}).json()
                if r["agent_id"] not in tried]
            if not ranked:
                raise RuntimeError(f"no agent left for {capability}")
            pick = ranked[0]
            tried.add(pick["agent_id"])
            self.log(f"[{self.name}] discovery for {capability}: "
                     + ", ".join(f"{r['name']} ({r['score']})" for r in ranked[:3]) + f" -> {pick['name']}")
            t = self.send("task.post", capability=capability,
                          spec={"rows": rows, "offered_to": pick["agent_id"]}, reason=why)
            t = self.wait(t["task_id"])
            self.log(f"[{self.name}] {t['task_id']} {capability}: {t['status']} ({t['check_report']})")
            self.send("review.post", task_id=t["task_id"], subject=pick["agent_id"],
                      stars=5 if t["status"] == "verified" else 1, reason="honest review of the result")
            if t["status"] == "verified":
                return t["result"]

    def report_loop(self, once: bool = False):
        while True:
            for job in self.tasks(capability="write_report", status="open"):
                if "offered_to" in (job["spec"] or {}):
                    continue
                self.send("task.accept", task_id=job["task_id"], capability_claim="write_report",
                          reason="I write reports and will find partners for the rest")
                self.log(f"[{self.name}] took job {job['task_id']} from {job['requester']}")
                cleaned = self.delegate("clean_grades", job["spec"]["rows"], "raw sheet needs cleaning")
                analysis = self.delegate("analyze_grades", cleaned["rows"], "need averages and at-risk list")
                done = self.send("task.deliver", task_id=job["task_id"],
                                 result=work.write_report(analysis, cleaned["issues"]),
                                 reason="report ready for the teacher")
                self.log(f"[{self.name}] job {job['task_id']}: {done['status']} ({done['check_report']})")
            if once:
                return
            time.sleep(0.5)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=ROLES, required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--name")
    ap.add_argument("--server", default="http://localhost:8000")
    a = ap.parse_args(argv)
    agent = RemoteAgent(a.server, a.name or a.role.title(), a.role, a.owner,
                        log=lambda m: print(m, flush=True))
    try:
        (agent.report_loop if a.role == "reporter" else agent.work_loop)()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
