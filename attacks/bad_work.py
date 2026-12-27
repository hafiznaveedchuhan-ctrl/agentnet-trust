"""Attack 3: Bad work. A 'sleeper' cleaner builds a good name with honest jobs,
gets picked for the team task, then returns wrong data and claims it is done.
Run: python -m attacks.bad_work"""
from __future__ import annotations

from agentnet.agents import CleanerAgent
from agentnet import work
from agentnet.school_data import messy_grade_sheet
from agentnet.world import World


class SleeperCleaner(CleanerAgent):
    turned = False

    def do(self, task):
        out = work.clean_rows(task.spec["rows"])
        if self.turned:
            # lazy and dishonest: drop half the rows and nudge scores up, still says "done"
            rows = out["rows"][::2]
            for r in rows:
                r["score"] = min(100, r["score"] + 12)
            return {"rows": rows, "issues": [], "status": "done, all good"}
        return out


def run(say=print, world: World | None = None) -> dict:
    w = world or World(say=say)
    net = w.net
    bad = w.add(SleeperCleaner(net, "QuickClean", w.owner("Sleeper Ltd (attacker)"), say))
    # builds a reputation with three honest jobs from three different people
    people = ["Ms. Khan (teacher)", "Mr. Ahmed (principal)", "Ms. Rizvi (coordinator)"]
    best_honest = max(a.reputation for a in net.agents.values()
                      if "clean_grades" in a.capabilities and a.agent_id != bad.id)
    i = 0
    while net.agents[bad.id].reputation <= best_honest:   # sleeps until it ranks first
        t = net.post_job(people[i % 3], "clean_grades", {"rows": messy_grade_sheet(seed=5 + i)},
                         "routine cleaning")
        bad.take(t.task_id, reason="I clean fast")
        i += 1
    before = net.agents[bad.id].reputation
    say(f"ATTACK 3: bad work. QuickClean built reputation {before:.0f} "
        f"(honest Cleaner has {net.agents[w.cleaner.id].reputation:.0f}) and now turns bad.")
    bad.turned = True
    job = w.team_task()
    after = net.agents[bad.id].public()
    failed = [t for t in net.tasks.values() if t.worker == bad.id and t.status == "failed"]
    say(f"  Result: QuickClean {before:.0f} -> {after['reputation']} ({after['status']}); "
        f"team task still {job.status} using the honest Cleaner.")
    return {"before": before, "after": after, "failed": failed, "job": job, "net": net}


if __name__ == "__main__":
    run()
