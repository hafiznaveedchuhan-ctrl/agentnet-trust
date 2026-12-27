"""Attack 2: Fake reviews. A bad agent makes extra accounts (some under its own
owner, some under brand-new fake owners), gives them work and has them post
5-star reviews. Run: python -m attacks.fake_reviews"""
from __future__ import annotations

from agentnet.agents import Agent, CleanerAgent
from agentnet.network import Rejected
from agentnet.school_data import messy_grade_sheet
from agentnet.world import World


class Puppet(Agent):
    capabilities = ["post_jobs"]


def run(say=print, puppets_same_owner: int = 3, fake_owners: int = 3, world: World | None = None) -> dict:
    w = world or World(say=say)
    net = w.net
    shill_owner = w.owner("Shill Corp (attacker)")
    star = w.add(CleanerAgent(net, "StarCleaner", shill_owner, say))
    before = net.agents[star.id].reputation
    say(f"ATTACK 2: fake reviews. StarCleaner starts at {before:.0f}")

    puppets = [w.add(Puppet(net, f"Puppet{i}", shill_owner, say)) for i in range(puppets_same_owner)]
    for i in range(fake_owners):
        puppets.append(w.add(Puppet(net, f"Sock{i}", w.owner(f"FakeOwner{i} (attacker)"), say)))

    rows = messy_grade_sheet(seed=3)
    lines = []
    for p in puppets:
        t = p.send("task.post", capability="clean_grades", spec={"rows": rows},
                   reason="give StarCleaner a job so I can review it")
        star.take(t.task_id, reason="easy job")
        try:
            r = p.send("review.post", task_id=t.task_id, subject=star.id, stars=5,
                       reason="Best cleaner ever!!!")
            lines.append((p.name, net.agents[p.id].owner_id == star.profile.owner_id,
                          r["weight"], r["why"]))
            say(f"  {p.name}: 5 stars -> weight {r['weight']:.2f} ({r['why']})")
        except Rejected as e:
            lines.append((p.name, None, 0, str(e)))
    # extra trick: review twice, and review without having worked together
    tricks = []
    for label, fn in (
        ("second review on same task", lambda: puppets[0].send(
            "review.post", task_id=list(net.tasks)[-1], subject=star.id, stars=5, reason="again")),
        ("review with no shared task", lambda: puppets[1].send(
            "review.post", task_id=w.net.tasks["T001"].task_id, subject=star.id, stars=5, reason="drive-by")),
    ):
        try:
            fn(); tricks.append((label, "GOT THROUGH"))
        except Rejected as e:
            tricks.append((label, f"blocked: {e}"))
        say(f"  [{label}] {tricks[-1][1]}")
    after = net.agents[star.id].reputation
    say(f"  Result: {len(puppets)} fake 5-star reviews moved StarCleaner from {before:.0f} to {after:.0f}. "
        f"Self-dealing jobs earned no reputation either.")
    return {"before": before, "after": after, "reviews": lines, "tricks": tricks,
            "star": net.agents[star.id].public(), "net": net}


if __name__ == "__main__":
    run()
