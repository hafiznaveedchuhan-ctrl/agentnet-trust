"""One command shows everything: the team task, human control, the three
attacks and a tamper check on the audit log.   python demo.py"""
from __future__ import annotations

from agentnet.network import Rejected
from agentnet.world import World
from attacks import bad_work, fake_reviews, impersonation


def line(title):
    print("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)


def main():
    line("1. TEAMWORK + DISCOVERY: three agents, three different owners, one real task")
    w = World()
    for a in w.net.agents.values():
        print(f"  {a.name:<9} owner={w.net.owners[a.owner_id].name:<18} can={a.capabilities} "
              f"allowed={a.permissions} rep={a.reputation:.0f}")
    job = w.team_task()
    print("\n" + job.result["text"])

    line("2. HUMAN CONTROL: a person stops an agent and the whole network")
    w.net.pause(w.analyst.id, by="Ms. Khan", reason="I want to check the Analyst's numbers first")
    try:
        w.team_task()
    except Rejected as e:
        print(f"  Team task with Analyst paused -> stopped safely: {e}")
    w.net.resume(w.analyst.id, by="Ms. Khan", reason="numbers checked")
    w.net.pause_all(by="Mr. Ahmed", reason="end of school day")
    try:
        w.cleaner.send("task.post", capability="clean_grades", spec={"rows": []}, reason="test")
    except Rejected as e:
        print(f"  Any agent action while the network is paused -> {e}")
    w.net.resume_all(by="Mr. Ahmed", reason="back on")
    a = w.cleaner.profile
    try:
        w.cleaner.send("contact.parent", to="parent@example.com", reason="send report")
    except Rejected as e:
        print(f"  Cleaner tries an action its owner never allowed -> {e}")
    print("  Last 5 log entries (what, who, why):")
    for ev in w.net.log.events[-5:]:
        print(f"    #{ev.seq} {ev.action:<18} {w.net._name(ev.actor) if not ev.actor.startswith('human') else ev.actor:<20} {ev.reason}")

    line("3. ATTACK 1: IMPERSONATION")
    impersonation.run()
    line("4. ATTACK 2: FAKE REVIEWS")
    fake_reviews.run()
    line("5. ATTACK 3: BAD WORK")
    bad_work.run()

    line("6. BONUS: tamper-evident log")
    ok, _ = w.net.log.verify()
    print(f"  Log of {len(w.net.log.events)} events verifies: {ok}")
    w.net.log.events[5].reason = "edited to hide something"
    ok, at = w.net.log.verify()
    print(f"  After someone edits event #5 in place: verifies={ok}, broken at event #{at}")


if __name__ == "__main__":
    main()
