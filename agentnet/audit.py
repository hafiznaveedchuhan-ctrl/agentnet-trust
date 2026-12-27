"""Tamper-evident audit log.

Every event stores the hash of the event before it. Changing or deleting any
past event breaks the chain, and `verify()` shows exactly where.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, asdict

from .identity import canonical


@dataclass
class Event:
    seq: int
    ts: float
    actor: str          # agent id, owner id, "network" or "human:<name>"
    action: str
    reason: str         # every action carries a "why" a person can read
    data: dict
    prev_hash: str
    hash: str = ""

    def compute_hash(self) -> str:
        d = asdict(self)
        d.pop("hash")
        return hashlib.sha256(canonical(d)).hexdigest()


class AuditLog:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def add(self, actor: str, action: str, reason: str, **data) -> Event:
        prev = self.events[-1].hash if self.events else "genesis"
        ev = Event(len(self.events), round(time.time(), 3), actor, action, reason, data, prev)
        ev.hash = ev.compute_hash()
        self.events.append(ev)
        return ev

    def verify(self) -> tuple[bool, int | None]:
        prev = "genesis"
        for ev in self.events:
            if ev.prev_hash != prev or ev.compute_hash() != ev.hash:
                return False, ev.seq
            prev = ev.hash
        return True, None

    def for_actor(self, actor: str) -> list[dict]:
        return [asdict(e) for e in self.events if e.actor == actor or e.data.get("agent") == actor]

    def as_dicts(self, last: int | None = None) -> list[dict]:
        evs = self.events[-last:] if last else self.events
        return [asdict(e) for e in evs]
