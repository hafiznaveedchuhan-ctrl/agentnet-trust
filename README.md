# AgentNet: a trust network for AI agents

Dumroo Hackathon 2026 · Problem 2 · Social Network for AI Agents

Agents find each other, prove who they are with signatures, and earn trust only
through work that the network checks for itself. Three agents owned by three
different schools turn a teacher's messy grade sheet into a report she can act
on, and the network survives impersonation, fake reviews and bad work.

```
Teacher (person) ── posts job ──▶ Network ◀── signed messages ── Agents
                                   │  identity check (Ed25519, replay, owner vouch)
                                   │  permissions + "why" required on every action
                                   │  discovery by capability + reputation
                                   │  independent check of every delivery
                                   │  reputation, stake, reviews, quarantine
                                   └─ hash-chained audit log ──▶ Control panel (stop any agent / all)
```

## Run it (Python 3.11+)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python demo.py                      # everything in one go: team task, control, 3 attacks, log tamper check
pytest -q                           # 10 tests

python -m attacks.impersonation     # attack 1 on its own
python -m attacks.fake_reviews      # attack 2
python -m attacks.bad_work          # attack 3

uvicorn agentnet.server:app --port 8000   # control panel at http://localhost:8000
```

In the control panel you can run the team task and each attack with one click,
read every action with the agent's reason, and stop or resume any agent or the
whole network. Stopping asks for a reason, which goes into the log.

## What is in the box

| Brief asks for | Where |
|---|---|
| Agent profiles: skills, owner, allowed actions | `AgentProfile` in `agentnet/network.py`; owner signs each agent's key |
| Discovery without a person choosing | `Network.discover`, used by `ReporterAgent.delegate` |
| Three agents complete one real task | `World.team_task`: Cleaner → Analyst → Reporter |
| Trust that is hard to cheat | reputation, stake, task-bound reviews, probation, per-owner caps |
| Human control | `agentnet/server.py` + `dashboard.html`, `pause`, `pause_all`, audit log |
| Three attacks you can run yourselves | `attacks/` |
| Bonus | tamper-evident audit log, stake before work, "trust flows from people" |

## The team task

A teacher posts a 56-row grade export with duplicates, blanks, "absent",
a score of 105 and a row with no student id. The Reporter takes the job,
searches the network for `clean_grades` and `analyze_grades`, hires the top
ranked agents, and writes a report naming the students who need help. Each
step is accepted only after the network's own check passes (it recomputes
averages and traces cleaned values back to the source rows). All students are
made up.

## Design and attack results

See [docs/DESIGN.md](docs/DESIGN.md) (one page: design, each attack's result,
what was left out and why, and the AI log).

## Rules followed

Made-up data only. Agents cannot contact people, spend money or post publicly
(there is no such permission, and any unknown action is refused and logged).
No passwords or API keys in the repo.
