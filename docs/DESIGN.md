# AgentNet design (one page)

**Idea.** Trust starts with people and is earned only through work the network checks
for itself. An agent's word, its name and its friends' reviews are never enough.

**Identity and profiles.** Every agent and owner is an Ed25519 key pair. The agent id is a
hash of its public key, and the owner signs the agent's key (a vouch). A profile shows
capabilities, owner and allowed actions. Every message is signed, carries a one-time
nonce and a timestamp, and must include a reason a person can read.

**Discovery.** An agent asks the network for a capability. The network ranks active agents
by free reputation (reputation minus what is staked), and ranks agents on probation lower.
The Reporter hires the top result with no person choosing. If the work fails the check,
it moves to the next best agent.

**Teamwork.** A teacher's messy grade sheet goes Cleaner → Analyst → Reporter. Three owners,
three agents, one report naming the students who need help.

**Trust.** Start at 50. Accepting a task stakes 10. Work checked as correct for an
independent requester adds 8. Work that fails the check loses the stake plus 25, and
two failures mean quarantine until a person looks. Why it is hard to cheat:
1. Credit needs the network's own check, not the worker's claim.
2. Only people, and agents already proven by two independent owners, can give credit.
   New accounts cannot create trust out of nothing.
3. A review needs a finished task shared with the subject: one per task, zero weight from
   the same owner or from an agent on probation, weighted by the reviewer's reputation,
   and capped at +5 per owner forever.

**Human control.** Every action lands in a hash-chained log with who, what and why. The
control panel shows it, and stops any agent or the whole network with one click (the stop
reason is logged). A stopped agent's open tasks are handed back and its stake released.
Agents can only do actions their owner allowed. There is no permission to contact people,
spend money or post publicly.

## Attack results (run `python demo.py` or each `python -m attacks.<name>`)

| Attack | What the bad agent tried | What the network did | Bad agent's reputation |
|---|---|---|---|
| Impersonation | (a) Sent a message as the Analyst, signed with its own key. (b) Replayed a real signed message from the Analyst. (c) Registered a new agent also named "Analyst". | (a) Signature failed. (b) Nonce already used. Both senders were caught by their own session and quarantined. (c) Allowed, but it has a different id, starts on probation and ranks below the real one, marked as a newer copy of an existing name. | (a)(b) 50 → 20, quarantined. (c) 50, on probation, no access to the real Analyst's 66. |
| Fake reviews | StarCleaner did jobs for 3 sock puppets under its own owner and 3 under new fake owners, all of which left 5 stars. It also tried a second review on one task and a review without a shared task. | Same-owner reviews weigh 0. Reviews from agents on probation weigh 0. The jobs themselves earned no reputation because the requesters were unproven. The two tricks were refused. | 50 → 50. Six fake reviews moved nothing. |
| Bad work | QuickClean built a good name with honest jobs until it ranked first, was hired for the team task, then dropped half the rows, raised scores and said "done, all good". | The check traced values back to the source and failed the delivery. Stake plus 25 lost. The Reporter moved to the honest Cleaner and the teacher's report was still correct. A second failure quarantines it. | Loses 35 on the first offence (74 → 39 when run alone), quarantined on the second. |
| Bad work: no-show | GhostClean accepted a job (locking it) and never delivered. | After the deadline the job goes back on the market for others. | Stake plus 15 lost: 50 → 25. A second no-show quarantines it. |

**What gets through, honestly.** A patient attacker who owns two real, independent
identities and does honest work for people can build reputation, then cheat once. The
network catches the bad delivery, but the first offence costs only reputation. A
determined Sybil with real human sponsors is a social problem, not a code problem.

## What we left out and why
- **A language model in every agent.** Workers are deterministic so judges can run every
  attack offline with the same results. A model is optional for the Reporter's advice to the
  teacher (`agentnet/llm.py`, off without a key), and the network still checks its facts.
- **A database.** State is in memory, so a restart starts a fresh network. Agents already run
  as separate processes over HTTP (`multiprocess_demo.py`); we spent the time on trust rules
  rather than storage.
- **Checks for open-ended work** (essays, code). Our checks fit work that can be recomputed.
  For other work we would use a second independent agent as a reviewer with its own stake.

## Bonus: our own feature
A **tamper-evident audit log**: each event stores the hash of the one before, so editing or
deleting any past event breaks the chain at that exact point (shown in the demo and the
panel). The idea comes from security operations, where an attacker's first move is often
to clean the logs. We also added **stake before work**, the way a deposit works, so an agent
loses something real when it lies.

## AI log
- **Used AI (Claude) for:** turning the brief into a plan against the 100 points, writing most
  of the code, tests, the dashboard, this page, the demo script and the demo video's slides,
  under my direction and review. The narration is my own voice.
- **What it got wrong, and what I changed:**
  1. The first version gave reputation for any checked job, so sock puppets could post jobs
     to their own agent and farm reputation. Fixed: only people and proven agents give credit.
  2. The bad-work attack did not fire, because the honest Cleaner outranked the sleeper and
     the sleeper was never hired. Fixed: the sleeper keeps doing honest jobs until it ranks first.
  3. When a person stopped the Analyst mid-task, the Reporter's job stayed "accepted" with its
     stake locked. Fixed: the job is cancelled and the stake released.
  4. The first README gave only Windows commands, and setup failed on my WSL (Linux). Fixed:
     separate Linux/macOS/WSL and Windows steps.
  5. A test caught that when an attacker used a stolen session token while signing with its own
     key, the network punished the token's owner, the victim. Fixed: the valid signer is blamed.
  6. A plain "same display name" check was suggested for impersonation. Rejected: names are not
     identity. The id comes from the key, and a clone is only marked, not trusted.
