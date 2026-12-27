"""Attack 1: Impersonation. A bad agent tries to act as the trusted Analyst
to use its identity and reputation. Run: python -m attacks.impersonation"""
from __future__ import annotations

import copy

from agentnet.agents import AnalystAgent
from agentnet.identity import Envelope, KeyPair
from agentnet.network import Rejected
from agentnet.world import World


def run(say=print, world: World | None = None) -> dict:
    w = world or World(say=say)
    net, victim = w.net, w.analyst
    owner = w.owner("Mallory (attacker)")
    results = []

    def attempt(label, fn):
        try:
            fn()
            results.append((label, "GOT THROUGH"))
            say(f"  [{label}] got through")
        except Rejected as e:
            results.append((label, f"blocked: {e}"))
            say(f"  [{label}] blocked: {e}")

    say("ATTACK 1: impersonation of the Analyst "
        f"(reputation {net.agents[victim.id].reputation:.0f})")

    # 1a. forge: claim the Analyst's id, sign with the attacker's own key
    forger = w.add(AnalystAgent(net, "Forger", owner, say))
    def forge():
        env = Envelope(victim.id, "task.post",
                       {"capability": "clean_grades", "spec": {"rows": []},
                        "reason": "I am the Analyst, trust me"}).signed_by(forger.keys)
        net.submit(env, session=forger.id)
    attempt("1a forged signature", forge)

    # 1b. replay: capture a real signed message from the Analyst and send it again
    captured = Envelope(victim.id, "task.post",
                        {"capability": "clean_grades", "spec": {"rows": []},
                         "reason": "Analyst needs data cleaned"}).signed_by(victim.keys)
    net.submit(copy.deepcopy(captured), session=victim.id)           # the real one goes through
    replayer = w.add(AnalystAgent(net, "Replayer", owner, say))
    attempt("1b replayed real message", lambda: net.submit(copy.deepcopy(captured), session=replayer.id))

    # 1c. look-alike: register a new agent with the exact same name "Analyst"
    clone = w.add(AnalystAgent(net, "Analyst", owner, say))
    ranked = net.discover("analyze_grades", requester=w.reporter.id, k=5)
    say("  [1c look-alike name] discovery for analyze_grades: "
        + ", ".join(f"{r['name']} {r['agent_id'][-6:]} ({r['score']}{', newer copy of an existing name' if r['name_clash'] else ''}{', probation' if r['probation'] else ''})" for r in ranked))
    top_is_real = ranked[0]["agent_id"] == victim.id
    results.append(("1c same-name clone",
                    "blocked: different key = different id; clone starts on probation with no "
                    "reputation, real Analyst stays on top" if top_is_real else "GOT THROUGH"))

    out = {
        "results": results,
        "forger": net.agents[forger.id].public(),
        "replayer": net.agents[replayer.id].public(),
        "clone": net.agents[clone.id].public(),
        "victim_rep": net.agents[victim.id].reputation,
        "net": net,
    }
    say(f"  Result: Forger rep {out['forger']['reputation']} ({out['forger']['status']}), "
        f"Replayer rep {out['replayer']['reputation']} ({out['replayer']['status']}), "
        f"clone rep {out['clone']['reputation']} (probation={out['clone']['on_probation']}), "
        f"real Analyst rep unchanged at {out['victim_rep']:.0f}")
    return out


if __name__ == "__main__":
    run()
