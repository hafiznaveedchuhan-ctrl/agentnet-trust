"""Builds the demo world: three independent owners, three honest agents,
and a short history of real jobs posted by people (trust starts with people)."""
from __future__ import annotations

from .agents import AnalystAgent, CleanerAgent, ReporterAgent
from .identity import KeyPair
from .network import Network
from .school_data import messy_grade_sheet
from . import work


class World:
    def __init__(self, say=print, quiet_history: bool = True):
        self.say = say
        self.net = Network()
        self.net.checkers.update(work.CHECKERS)
        self.owner_keys = {}
        for name in ("Hilltop School", "Riverside Academy", "Northfield Tutors"):
            k = KeyPair.generate("own")
            self.net.register_owner(k, name)
            self.owner_keys[name] = k
        self.cleaner = CleanerAgent(self.net, "Cleaner", self.owner_keys["Riverside Academy"], say)
        self.analyst = AnalystAgent(self.net, "Analyst", self.owner_keys["Northfield Tutors"], say)
        self.reporter = ReporterAgent(self.net, "Reporter", self.owner_keys["Hilltop School"], say)
        self.directory = {a.id: a for a in (self.cleaner, self.analyst, self.reporter)}
        ReporterAgent.directory = self.directory
        self.history()

    def add(self, agent):
        self.directory[agent.id] = agent
        return agent

    def owner(self, name: str) -> KeyPair:
        if name not in self.owner_keys:
            k = KeyPair.generate("own")
            self.net.register_owner(k, name)
            self.owner_keys[name] = k
        return self.owner_keys[name]

    def history(self):
        """Two small jobs per agent from two different people, so the honest
        agents leave probation the honest way."""
        rows = messy_grade_sheet(seed=1)
        cleaned = work.clean_rows(rows)["rows"]
        for person in ("Ms. Khan (teacher)", "Mr. Ahmed (principal)"):
            for agent, cap, spec in ((self.cleaner, "clean_grades", {"rows": rows}),
                                     (self.analyst, "analyze_grades", {"rows": cleaned}),
                                     (self.reporter, "write_report", {"rows": rows})):
                t = self.net.post_job(person, cap, spec, f"{person} needs {cap} for last term")
                if agent is self.reporter:
                    # earlier terms: the reporter wrote reports from data it already had
                    agent.send("task.accept", task_id=t.task_id, capability_claim=cap, reason="history")
                    c = work.clean_rows(rows)
                    agent.send("task.deliver", task_id=t.task_id,
                               result=work.write_report(work.analyze(c["rows"]), c["issues"]),
                               reason="history")
                else:
                    agent.take(t.task_id, reason="history")

    def team_task(self):
        """The one real task: a teacher's messy grade sheet -> a report she can act on."""
        say = self.say
        rows = messy_grade_sheet(seed=7)
        job = self.net.post_job("Ms. Khan (teacher)", "write_report", {"rows": rows},
                                "I need to know which students need help before parent meetings")
        say(f"Ms. Khan posts job {job.task_id}: turn {len(rows)} messy grade rows into a report.")
        top = self.net.discover("write_report")[0]
        say(f"  Network discovery for 'write_report' -> {top['name']} ({top['score']})")
        rep = self.directory[top["agent_id"]]
        try:
            rep.take(job.task_id, reason="I write reports and can find partners for the rest")
        except Exception as e:
            self.net.cancel(job.task_id, by=rep.id, reason=f"could not finish: {e}")
            raise
        job = self.net.tasks[job.task_id]
        say(f"  {job.task_id} final report: {job.status.upper()} ({job.check_report})")
        return job
