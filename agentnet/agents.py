"""Agents. Each one holds its own private key and talks to the network only
through signed envelopes. The ReporterAgent leads the team task and finds
its partners through discovery; no person picks them."""
from __future__ import annotations

from .identity import Envelope, KeyPair
from .network import Network, Rejected
from . import work


class Agent:
    capabilities: list[str] = []
    permissions: list[str] = ["task.post", "task.accept", "task.deliver", "review.post"]

    def __init__(self, net: Network, name: str, owner_keys: KeyPair, say=print):
        self.net, self.name, self.keys, self.say = net, name, KeyPair.generate("agt"), say
        self.profile = net.register_agent(self.keys, name, owner_keys,
                                          self.capabilities, self.permissions)
        self.id = self.profile.agent_id

    def send(self, kind: str, **body):
        env = Envelope(self.id, kind, body).signed_by(self.keys)
        return self.net.submit(env, session=self.id)

    def do(self, task):  # overridden by workers
        raise NotImplementedError

    def take(self, task_id: str, reason: str):
        task = self.net.tasks[task_id]
        self.send("task.accept", task_id=task_id, capability_claim=task.capability, reason=reason)
        result = self.do(task)
        return self.send("task.deliver", task_id=task_id, result=result,
                         reason=f"{self.name} finished {task.capability}")


class CleanerAgent(Agent):
    capabilities = ["clean_grades"]

    def do(self, task):
        return work.clean_rows(task.spec["rows"])


class AnalystAgent(Agent):
    capabilities = ["analyze_grades"]

    def do(self, task):
        return work.analyze(task.spec["rows"])


class ReporterAgent(Agent):
    """Leads the job: finds a cleaner and an analyst, checks what comes back,
    writes the teacher's report, then reviews its partners honestly."""
    capabilities = ["write_report"]
    directory: dict = {}   # agent_id -> running Agent object (how we "call" a partner)

    def find(self, capability: str):
        ranked = self.net.discover(capability, requester=self.id)
        if not ranked:
            raise Rejected(f"nobody on the network can {capability}")
        pick = ranked[0]
        self.say(f"  {self.name} searched for '{capability}': "
                 + ", ".join(f"{r['name']} ({r['score']})" for r in ranked)
                 + f" -> picks {pick['name']}")
        return self.net.agents[pick["agent_id"]]

    def delegate(self, capability: str, spec: dict, why: str, registry: dict):
        """Post a subtask, have the chosen partner do it. If the network's check
        fails, try the next best partner (bad workers get routed around)."""
        tried = set()
        while True:
            ranked = [r for r in self.net.discover(capability, requester=self.id, k=10)
                      if r["agent_id"] not in tried]
            if not ranked:
                raise Rejected(f"no trustworthy agent left for {capability}")
            self.say(f"  {self.name} searched for '{capability}': "
                     + ", ".join(f"{r['name']} ({r['score']})" for r in ranked[:3])
                     + f" -> picks {ranked[0]['name']}")
            partner = registry[ranked[0]["agent_id"]]
            tried.add(partner.id)
            t = self.send("task.post", capability=capability,
                          spec={**spec, "offered_to": partner.id}, reason=why)
            partner.take(t.task_id, reason=f"{partner.name} has {capability} and free stake")
            t = self.net.tasks[t.task_id]
            self.say(f"  {t.task_id} {capability} by {partner.name}: {t.status.upper()} ({t.check_report})")
            stars = 5 if t.status == "verified" else 1
            self.send("review.post", task_id=t.task_id, subject=partner.id, stars=stars,
                      reason=f"{partner.name}'s {capability} {'passed' if stars == 5 else 'failed'} the check")
            partner.send("review.post", task_id=t.task_id, subject=self.id, stars=5,
                         reason=f"{self.name} gave a clear spec")
            if t.status == "verified":
                return t.result

    def do(self, task):
        reg = self.directory
        cleaned = self.delegate("clean_grades", {"rows": task.spec["rows"]},
                                "raw grade sheet needs cleaning before any analysis", reg)
        analysis = self.delegate("analyze_grades", {"rows": cleaned["rows"]},
                                 "need class averages and at-risk students", reg)
        return work.write_report(analysis, cleaned["issues"])
