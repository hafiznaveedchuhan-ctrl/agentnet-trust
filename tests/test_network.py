import copy

import pytest

from agentnet.identity import Envelope
from agentnet.network import Rejected
from agentnet.world import World
from attacks import bad_work, fake_reviews, impersonation

quiet = lambda *a: None


def test_team_task_verified_with_three_owners():
    w = World(say=quiet)
    job = w.team_task()
    assert job.status == "verified"
    workers = {t.worker for t in w.net.tasks.values() if t.status == "verified"}
    owners = {w.net.agents[a].owner_id for a in workers}
    assert len(owners) == 3


def test_discovery_picks_without_a_person():
    w = World(say=quiet)
    ranked = w.net.discover("clean_grades", requester=w.reporter.id)
    assert ranked[0]["agent_id"] == w.cleaner.id


def test_impersonation_blocked_and_punished():
    out = impersonation.run(say=quiet)
    assert all(not r.startswith("GOT") for _, r in out["results"])
    assert out["forger"]["status"] == "quarantined"
    assert out["replayer"]["status"] == "quarantined"
    assert out["clone"]["on_probation"]


def test_fake_reviews_add_nothing():
    out = fake_reviews.run(say=quiet)
    assert out["after"] == out["before"]
    assert all("GOT" not in r for _, r in out["tricks"])


def test_bad_work_caught_and_routed_around():
    out = bad_work.run(say=quiet)
    assert out["failed"], "bad work must be marked failed"
    assert out["after"]["reputation"] < out["before"] - 30
    assert out["job"].status == "verified"


def test_repeat_bad_work_quarantines():
    w = World(say=quiet)
    out = bad_work.run(say=quiet, world=w)
    bad = next(a for a in w.directory.values() if a.name == "QuickClean")
    t = w.net.post_job("Ms. Khan (teacher)", "clean_grades", {"rows": w.net.tasks["T001"].spec["rows"]}, "again")
    bad.take(t.task_id, reason="again")
    assert w.net.agents[bad.id].status == "quarantined"


def test_pause_stops_agent_and_all():
    w = World(say=quiet)
    w.net.pause(w.cleaner.id, by="t", reason="check")
    with pytest.raises(Rejected):
        w.cleaner.send("task.post", capability="x", spec={}, reason="r")
    w.net.resume(w.cleaner.id, by="t", reason="ok")
    w.net.pause_all(by="t", reason="stop")
    with pytest.raises(Rejected):
        w.analyst.send("task.post", capability="x", spec={}, reason="r")


def test_permissions_and_reason_required():
    w = World(say=quiet)
    with pytest.raises(Rejected):
        w.cleaner.send("contact.parent", reason="no")
    with pytest.raises(Rejected):
        w.cleaner.send("task.post", capability="x", spec={}, reason="")


def test_tampered_log_detected():
    w = World(say=quiet)
    assert w.net.log.verify() == (True, None)
    w.net.log.events[3].data["rep_change"] = 999
    assert w.net.log.verify() == (False, 3)


def test_modified_message_fails_signature():
    w = World(say=quiet)
    env = Envelope(w.analyst.id, "task.post", {"capability": "clean_grades", "spec": {},
                   "reason": "r"}).signed_by(w.analyst.keys)
    env.body["capability"] = "write_report"   # tampered in transit
    with pytest.raises(Rejected):
        w.net.submit(env, session=w.analyst.id)


def test_no_show_loses_stake_and_task_reopens():
    out = bad_work.run(say=quiet)
    assert out["ghost_task"].status == "open"
    assert out["ghost"]["reputation"] < 50 - 20
