from fastapi.testclient import TestClient

from agentnet.webapp import app

c = TestClient(app)


def test_page_and_fresh_network():
    assert c.get("/").status_code == 200
    s = c.post("/api/replay", json={"steps": []}).json()
    assert len(s["agents"]) == 3 and s["log_ok"]


def test_replay_is_stateless_and_human_stop_works():
    s = c.post("/api/replay", json={"steps": [{"run": "team"}, {"pause": "Analyst", "reason": "check"}, {"run": "team"}]}).json()
    assert any("no trustworthy agent left" in l for l in s["console"])
    again = c.post("/api/replay", json={"steps": [{"run": "team"}]}).json()
    assert sum(t["status"] == "verified" for t in again["tasks"]) >= 3


def test_tamper_breaks_chain_and_bad_steps_refused():
    s = c.post("/api/replay", json={"steps": [{"run": "team"}, {"tamper": 5}]}).json()
    assert s["log_ok"] is False and s["log_broken_at"] == 5
    assert c.post("/api/replay", json={"steps": [{"nope": 1}]}).status_code == 400
