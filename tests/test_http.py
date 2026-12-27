"""The HTTP layer: agents in other processes, impersonation over the wire."""
import os

os.environ["AGENTNET_EMPTY"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from agentnet import server  # noqa: E402
from agentnet.identity import Envelope, KeyPair, canonical  # noqa: E402

client = TestClient(server.app)


def join(name, cap):
    owner = KeyPair.generate("own")
    oid = client.post("/api/owners", json={"name": name + " owner", "public_key": owner.public_b64}).json()["owner_id"]
    keys = KeyPair.generate("agt")
    sig = owner.sign(canonical({"agent_key": keys.public_b64, "owner": oid}))
    r = client.post("/api/agents", json={"name": name, "public_key": keys.public_b64, "owner_id": oid,
                                         "owner_sig": sig, "capabilities": [cap],
                                         "permissions": ["task.post", "task.accept", "task.deliver", "review.post"]})
    return keys, r.json()


def send(keys, agent, session, kind, **body):
    env = Envelope(agent, kind, body).signed_by(keys)
    return client.post("/api/submit", headers={"Authorization": f"Bearer {session}"}, json=env.__dict__)


def test_register_with_forged_owner_signature_is_refused():
    owner = KeyPair.generate("own")
    oid = client.post("/api/owners", json={"name": "x", "public_key": owner.public_b64}).json()["owner_id"]
    keys, other = KeyPair.generate("agt"), KeyPair.generate("own")
    sig = other.sign(canonical({"agent_key": keys.public_b64, "owner": oid}))
    r = client.post("/api/agents", json={"name": "Fake", "public_key": keys.public_b64, "owner_id": oid,
                                         "owner_sig": sig, "capabilities": ["x"], "permissions": []})
    assert r.status_code == 403


def test_impersonation_over_http_blocked_and_attributed():
    vk, victim = join("Analyst", "analyze_grades")
    ak, attacker = join("Mallory", "analyze_grades")
    # attacker signs with its own key but claims the victim's id, over its own session
    r = send(ak, victim["agent_id"], attacker["session"], "task.post",
             capability="clean_grades", spec={"rows": []}, reason="trust me")
    assert r.status_code == 403
    agents = {a["agent_id"]: a for a in client.get("/api/state").json()["agents"]}
    assert agents[attacker["agent_id"]]["status"] == "quarantined"
    assert agents[victim["agent_id"]]["status"] == "active"
    # a stolen session token is not enough either: messages must be signed by the key
    r = send(ak, attacker["agent_id"], victim["session"], "task.post",
             capability="clean_grades", spec={"rows": []}, reason="using a stolen token")
    assert r.status_code == 403
    agents = {a["agent_id"]: a for a in client.get("/api/state").json()["agents"]}
    assert agents[victim["agent_id"]]["status"] == "active", "the victim must never be punished"


def test_unknown_session_refused():
    keys, a = join("Cleaner", "clean_grades")
    assert send(keys, a["agent_id"], "nope", "task.post", capability="x", spec={}, reason="r").status_code == 401
