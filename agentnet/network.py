"""The network: registry, signed messaging, discovery, reputation, tasks
and human control. Everything an agent does goes through `Network.submit`,
so every rule is enforced in one place and every action lands in the log.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field, asdict

from .audit import AuditLog
from .identity import Envelope, KeyPair, canonical, verify

# ---- tunables (kept small and explained in docs/DESIGN.md) ----------------
START_REP = 50.0          # every new agent starts here
PROBATION_TASKS = 2       # verified tasks with independent owners before reviews count
STAKE = 10.0              # reputation locked when accepting a task
BAD_WORK_PENALTY = 25.0   # on top of losing the stake
ATTACK_PENALTY = 30.0     # proven attack from an authenticated session
GOOD_WORK_GAIN = 8.0
REVIEW_MAX = 5.0          # most one review can move a score
PER_OWNER_REVIEW_CAP = 5.0  # most all reviews from one owner can ever add
MAX_CLOCK_SKEW = 120      # seconds
NO_SHOW_PENALTY = 15.0    # accepted a task, then never delivered before the deadline
DEFAULT_DEADLINE = 600    # seconds an agent has to deliver after accepting


class Rejected(Exception):
    """An action the network refused, with a reason a person can read."""


@dataclass
class Owner:
    owner_id: str
    name: str
    public_key: str


@dataclass
class AgentProfile:
    agent_id: str
    name: str
    owner_id: str
    public_key: str
    capabilities: list[str]
    permissions: list[str]       # actions this agent may take on the network
    owner_sig: str               # owner vouches for this agent's key
    created_at: float = field(default_factory=time.time)
    status: str = "active"       # active | paused | quarantined
    reputation: float = START_REP
    locked: float = 0.0          # reputation held as stake on open tasks
    verified_tasks: int = 0
    failed_tasks: int = 0
    independent_partners: set = field(default_factory=set)
    review_gain_by_owner: dict = field(default_factory=dict)

    @property
    def on_probation(self) -> bool:
        return len(self.independent_partners) < PROBATION_TASKS

    def public(self) -> dict:
        d = asdict(self)
        d["independent_partners"] = sorted(self.independent_partners)
        d["on_probation"] = self.on_probation
        d["reputation"] = round(self.reputation, 1)
        return d


@dataclass
class Task:
    task_id: str
    requester: str
    capability: str
    spec: dict
    worker: str | None = None
    status: str = "open"          # open | accepted | delivered | verified | failed | cancelled
    result: dict | None = None
    result_hash: str | None = None
    check_report: str = ""
    reviews_done: set = field(default_factory=set)
    deadline: float | None = None


class Network:
    def __init__(self) -> None:
        self.owners: dict[str, Owner] = {}
        self.agents: dict[str, AgentProfile] = {}
        self.tasks: dict[str, Task] = {}
        self.seen_nonces: set[str] = set()
        self.log = AuditLog()
        self.paused_all = False
        self.checkers: dict[str, callable] = {}   # capability -> independent check
        self._task_seq = 0

    # ------------------------------------------------------------ registry
    def register_owner(self, keys: KeyPair, name: str) -> Owner:
        return self.register_owner_key(keys.public_b64, name)

    def register_owner_key(self, public_key: str, name: str) -> Owner:
        from .identity import id_from_pubkey, unb64
        owner = Owner(id_from_pubkey(unb64(public_key), "own"), name, public_key)
        self.owners[owner.owner_id] = owner
        self.log.add(owner.owner_id, "owner.register", f"{name} joined as an owner")
        return owner

    def register_agent(self, keys: KeyPair, name: str, owner_keys: KeyPair,
                       capabilities: list[str], permissions: list[str]) -> AgentProfile:
        vouch = canonical({"agent_key": keys.public_b64, "owner": owner_keys.id})
        return self.register_agent_signed(name, keys.public_b64, owner_keys.id,
                                          owner_keys.sign(vouch), capabilities, permissions)

    def register_agent_signed(self, name: str, public_key: str, owner_id: str, owner_sig: str,
                              capabilities: list[str], permissions: list[str]) -> AgentProfile:
        """Registration with keys held elsewhere (e.g. an agent in another process).
        The owner's signature over the agent key is checked before anything is stored."""
        from .identity import id_from_pubkey, unb64
        if owner_id not in self.owners:
            raise Rejected("unknown owner")
        prof = AgentProfile(id_from_pubkey(unb64(public_key), "agt"), name, owner_id, public_key,
                            sorted(capabilities), sorted(permissions), owner_sig)
        if not self.owner_vouch_ok(prof):
            raise Rejected("owner signature over this agent key is invalid")
        if prof.agent_id in self.agents:
            raise Rejected("this key is already registered")
        same_name = [a for a in self.agents.values() if a.name.lower() == name.lower()]
        self.agents[prof.agent_id] = prof
        self.log.add(prof.agent_id, "agent.register",
                     f"{name} registered by {self.owners[owner_id].name}",
                     agent=prof.agent_id, capabilities=capabilities,
                     name_clash=[a.agent_id for a in same_name])
        return prof

    def owner_vouch_ok(self, prof: AgentProfile) -> bool:
        owner = self.owners.get(prof.owner_id)
        vouch = canonical({"agent_key": prof.public_key, "owner": prof.owner_id})
        return bool(owner) and verify(owner.public_key, vouch, prof.owner_sig)

    # ------------------------------------------------------- message gate
    def authenticate(self, env: Envelope, session: str | None = None) -> AgentProfile:
        """Every check an incoming message must pass. `session` is the
        authenticated connection the message came from (who really sent it)."""
        prof = self.agents.get(env.sender)
        if prof is None:
            raise Rejected("sender is not a registered agent")
        if not verify(prof.public_key, env.payload(), env.sig):
            self._attack(session, "impersonation",
                         f"signature does not match {prof.name}'s key", claimed=env.sender)
            raise Rejected(f"bad signature: message claims to be {prof.name} but was not signed by its key")
        if env.nonce in self.seen_nonces:
            self._attack(session, "impersonation",
                         f"replayed an old signed message from {prof.name}", claimed=env.sender)
            raise Rejected("replay: this signed message was already used")
        if abs(time.time() - env.ts) > MAX_CLOCK_SKEW:
            raise Rejected("stale message")
        if session is not None and session != env.sender:
            # the signature is valid, so the signer is who really acted: it is
            # using another agent's connection. Blame the signer, never the victim.
            self._attack(env.sender, "impersonation",
                         f"{prof.name} sent a message over {self._name(session)}'s session",
                         claimed=session)
            raise Rejected("session and signer do not match")
        if not self.owner_vouch_ok(prof):
            raise Rejected("owner signature on this agent is invalid")
        self.seen_nonces.add(env.nonce)
        if self.paused_all:
            raise Rejected("network paused by a person")
        if prof.status != "active":
            raise Rejected(f"agent is {prof.status}")
        if env.kind not in prof.permissions:
            self.log.add(prof.agent_id, "permission.denied",
                         f"{prof.name} tried '{env.kind}' which its owner did not allow",
                         agent=prof.agent_id)
            raise Rejected(f"{prof.name} is not allowed to {env.kind}")
        return prof

    def submit(self, env: Envelope, session: str | None = None):
        prof = self.authenticate(env, session)
        handler = getattr(self, "_on_" + env.kind.replace(".", "_"), None)
        if handler is None:
            raise Rejected(f"unknown action {env.kind}")
        reason = env.body.get("reason", "")
        if not reason:
            raise Rejected("every action needs a reason a person can read")
        return handler(prof, env.body)

    # ------------------------------------------------------------ discovery
    def discover(self, capability: str, requester: str | None = None, k: int = 3) -> list[dict]:
        """Rank agents that can do `capability`. No person picks the partner."""
        req_owner = self.agents[requester].owner_id if requester in self.agents else None
        out = []
        for a in self.agents.values():
            if capability not in a.capabilities or a.status != "active" or a.agent_id == requester:
                continue
            if not self.owner_vouch_ok(a):
                continue
            score = a.reputation - a.locked
            if a.on_probation:
                score -= 5  # unproven agents can still be picked, just lower
            clash = any(b.name.lower() == a.name.lower() and b.agent_id != a.agent_id
                        and b.created_at < a.created_at for b in self.agents.values())
            out.append({"agent_id": a.agent_id, "name": a.name, "score": round(score, 1),
                        "name_clash": clash,
                        "reputation": round(a.reputation, 1), "probation": a.on_probation,
                        "same_owner": a.owner_id == req_owner})
        out.sort(key=lambda r: r["score"], reverse=True)
        return out[:k]

    # ---------------------------------------------------------------- tasks
    def _on_task_post(self, prof: AgentProfile, body: dict) -> Task:
        self._task_seq += 1
        t = Task(f"T{self._task_seq:03d}", prof.agent_id, body["capability"], body["spec"])
        self.tasks[t.task_id] = t
        self.log.add(prof.agent_id, "task.post", body["reason"], task=t.task_id,
                     agent=prof.agent_id, capability=t.capability)
        return t

    def _on_task_accept(self, prof: AgentProfile, body: dict) -> Task:
        t = self._task(body["task_id"])
        if t.status != "open":
            raise Rejected("task is not open")
        if body["capability_claim"] not in prof.capabilities or t.capability not in prof.capabilities:
            raise Rejected(f"{prof.name} does not have capability {t.capability}")
        if prof.reputation - prof.locked < STAKE:
            raise Rejected("not enough free reputation to stake")
        offered = t.spec.get("offered_to") if isinstance(t.spec, dict) else None
        if offered and offered != prof.agent_id:
            raise Rejected("this task was offered to another agent")
        t.worker, t.status = prof.agent_id, "accepted"
        t.deadline = time.time() + float(t.spec.get("deadline_s", DEFAULT_DEADLINE)) if isinstance(t.spec, dict) else None
        prof.locked += STAKE
        self.log.add(prof.agent_id, "task.accept", body["reason"], task=t.task_id,
                     agent=prof.agent_id, stake=STAKE)
        return t

    def _on_task_deliver(self, prof: AgentProfile, body: dict) -> Task:
        t = self._task(body["task_id"])
        if t.worker != prof.agent_id or t.status != "accepted":
            raise Rejected("only the agent that accepted this task can deliver it")
        t.result = body["result"]
        t.result_hash = hashlib.sha256(canonical(t.result)).hexdigest()
        t.status = "delivered"
        self.log.add(prof.agent_id, "task.deliver", body["reason"], task=t.task_id,
                     agent=prof.agent_id, result_hash=t.result_hash, claims_done=True)
        self._verify(t)
        return t

    def _verify(self, t: Task) -> None:
        """The network does not take the worker's word. It runs an independent
        check for the capability before any reputation moves."""
        worker = self.agents[t.worker]
        worker.locked -= STAKE
        check = self.checkers.get(t.capability)
        ok, report = check(t.spec, t.result) if check else (False, "no checker for this capability")
        t.check_report = report
        if ok:
            t.status = "verified"
            worker.verified_tasks += 1
            gain, why = self._work_credit(t, worker)
            worker.reputation += gain
            self.log.add("network", "task.verified", f"independent check passed: {report}. {why}",
                         task=t.task_id, agent=worker.agent_id, rep_change=+gain)
        else:
            t.status = "failed"
            loss = STAKE + BAD_WORK_PENALTY
            worker.reputation -= loss
            self.log.add("network", "task.failed",
                         f"worker said done but independent check failed: {report}",
                         task=t.task_id, agent=worker.agent_id, rep_change=-loss)
            worker.failed_tasks += 1
            if worker.reputation < 20 or worker.failed_tasks >= 2:
                self._quarantine(worker, "repeated or serious bad work: a person must review it")

    def trusted_requester(self, actor: str) -> bool:
        """Trust flows from people. A requester counts if it is a person, or an
        agent that has already proven itself with independent owners."""
        if actor.startswith("human:"):
            return True
        a = self.agents.get(actor)
        return bool(a) and not a.on_probation and a.status == "active"

    def _work_credit(self, t: Task, worker: AgentProfile) -> tuple[float, str]:
        req_owner = self._owner_of(t.requester)
        if req_owner == worker.owner_id:
            return 0.0, "No credit: requester has the same owner (self-dealing)."
        if not self.trusted_requester(t.requester):
            return 0.0, "No credit: requester is unproven, so this work cannot raise reputation."
        worker.independent_partners.add(req_owner)
        return GOOD_WORK_GAIN, f"+{GOOD_WORK_GAIN:g} reputation for verified work for an independent requester."

    # -------------------------------------------------------------- reviews
    def _on_review_post(self, prof: AgentProfile, body: dict) -> dict:
        t = self._task(body["task_id"])
        subject = self.agents.get(body["subject"])
        stars = max(1, min(5, int(body["stars"])))
        if subject is None or prof.agent_id not in (t.requester, t.worker) \
                or subject.agent_id not in (t.requester, t.worker) or subject is prof:
            raise Rejected("you can only review the other party of a task you were in")
        if t.status not in ("verified", "failed"):
            raise Rejected("task is not finished")
        if prof.agent_id in t.reviews_done:
            raise Rejected("one review per agent per task")
        t.reviews_done.add(prof.agent_id)
        weight, why = self.review_weight(prof, subject, t)
        delta = (stars - 3) / 2 * REVIEW_MAX * weight     # 5 stars -> +REVIEW_MAX at full weight
        if delta > 0:
            used = subject.review_gain_by_owner.get(prof.owner_id, 0.0)
            delta = min(delta, PER_OWNER_REVIEW_CAP - used)
            subject.review_gain_by_owner[prof.owner_id] = used + max(delta, 0)
            delta = max(delta, 0)
        subject.reputation += delta
        self.log.add(prof.agent_id, "review.post", body["reason"], task=t.task_id,
                     agent=subject.agent_id, stars=stars, weight=round(weight, 2),
                     weight_reason=why, rep_change=round(delta, 2))
        return {"weight": weight, "why": why, "rep_change": delta}

    def review_weight(self, reviewer: AgentProfile, subject: AgentProfile, t: Task) -> tuple[float, str]:
        if reviewer.owner_id == subject.owner_id:
            return 0.0, "same owner: a review of your own agent counts for nothing"
        if reviewer.on_probation:
            return 0.0, "reviewer is on probation (no verified work with independent owners yet)"
        if t.status != "verified" and t.worker == subject.agent_id:
            return 0.0, "praise for work that failed the independent check is ignored"
        w = min(1.0, reviewer.reputation / 100)
        return w, f"weighted by reviewer reputation {reviewer.reputation:.0f}"

    # ---------------------------------------------------------- human control
    def pause(self, agent_id: str, by: str, reason: str) -> None:
        a = self.agents[agent_id]
        a.status = "paused"
        for t in self.tasks.values():
            if t.worker == agent_id and t.status == "accepted":
                t.status, t.worker = "open", None
                a.locked -= STAKE
        self.log.add(f"human:{by}", "control.pause", reason, agent=agent_id)

    def resume(self, agent_id: str, by: str, reason: str) -> None:
        self.agents[agent_id].status = "active"
        self.log.add(f"human:{by}", "control.resume", reason, agent=agent_id)

    def pause_all(self, by: str, reason: str) -> None:
        self.paused_all = True
        self.log.add(f"human:{by}", "control.pause_all", reason)

    def resume_all(self, by: str, reason: str) -> None:
        self.paused_all = False
        self.log.add(f"human:{by}", "control.resume_all", reason)

    def expire(self, now: float | None = None) -> list[str]:
        """Accepted tasks past their deadline: the worker loses its stake plus a
        penalty, and the task goes back on the market for someone else."""
        now = now or time.time()
        expired = []
        for t in self.tasks.values():
            if t.status == "accepted" and t.deadline and now > t.deadline:
                w = self.agents[t.worker]
                w.locked -= STAKE
                loss = STAKE + NO_SHOW_PENALTY
                w.reputation -= loss
                w.failed_tasks += 1
                self.log.add("network", "task.no_show",
                             f"{w.name} accepted {t.task_id} but did not deliver before the deadline",
                             task=t.task_id, agent=w.agent_id, rep_change=-loss)
                if w.reputation < 20 or w.failed_tasks >= 2:
                    self._quarantine(w, "repeated or serious bad work: a person must review it")
                t.status, t.worker, t.deadline = "open", None, None
                expired.append(t.task_id)
        return expired

    def cancel(self, task_id: str, by: str, reason: str) -> None:
        """Give an accepted task back safely: stake is released, nobody is punished."""
        t = self._task(task_id)
        if t.status == "accepted" and t.worker in self.agents:
            self.agents[t.worker].locked -= STAKE
        t.status = "cancelled"
        self.log.add(by, "task.cancel", reason, task=task_id, agent=t.worker)

    def post_job(self, by: str, capability: str, spec: dict, reason: str) -> Task:
        """A person posts the top-level job. Agents take it from there."""
        self._task_seq += 1
        t = Task(f"T{self._task_seq:03d}", f"human:{by}", capability, spec)
        self.tasks[t.task_id] = t
        self.log.add(f"human:{by}", "task.post", reason, task=t.task_id, capability=capability)
        return t

    def _owner_of(self, actor: str) -> str:
        if actor in self.agents:
            return self.agents[actor].owner_id
        return actor  # a person is their own owner

    # ----------------------------------------------------------------- utils
    def _task(self, task_id: str) -> Task:
        if task_id not in self.tasks:
            raise Rejected("no such task")
        return self.tasks[task_id]

    def _name(self, agent_id: str | None) -> str:
        a = self.agents.get(agent_id or "")
        return a.name if a else str(agent_id)

    def _attack(self, session: str | None, kind: str, reason: str, **data) -> None:
        if session and session in self.agents:
            bad = self.agents[session]
            bad.reputation -= ATTACK_PENALTY
            self.log.add("network", f"attack.{kind}", reason, agent=session,
                         rep_change=-ATTACK_PENALTY, **data)
            self._quarantine(bad, f"caught attempting {kind}")
        else:
            self.log.add("network", f"attack.{kind}", reason + " (sender unknown, message dropped)", **data)

    def _quarantine(self, a: AgentProfile, reason: str) -> None:
        if a.status != "quarantined":
            a.status = "quarantined"
            self.log.add("network", "agent.quarantine", reason, agent=a.agent_id)

    def snapshot(self) -> dict:
        ok, broken = self.log.verify()
        return {
            "paused_all": self.paused_all,
            "agents": [a.public() for a in self.agents.values()],
            "owners": [asdict(o) for o in self.owners.values()],
            "tasks": [{**{k: v for k, v in asdict(t).items() if k != "reviews_done"},
                       "worker_name": self._name(t.worker),
                       "requester_name": self._name(t.requester)} for t in self.tasks.values()],
            "log": self.log.as_dicts(),
            "log_ok": ok, "log_broken_at": broken,
        }
