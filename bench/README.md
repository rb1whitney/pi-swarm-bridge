# Does a team beat one agent?

`run.py` gives the same bugs to different teams and lets hidden tests judge the result. The agents are not given those tests,
though an agent that went looking on your disk could find them.

```sh
python3 bench/run.py --check     # the bugs themselves, no agent and no cost
python3 bench/run.py --tricky claude:haiku claude:haiku,claude:haiku,claude:sonnet
```

A name without a comma is one agent alone: it gets the request and edits the files. A name with commas is a team, and goes
through a whole solve. This uses your logins and your quota, and it runs the code the agents
write as you, without a sandbox.

## What we saw

First rounds, 2026-12-22, each team once per bug. The same small model plans and builds everywhere, and only the reviewer
differs.

| Who | First 3 bugs | 10 tricky bugs | Turns for the 10 | Typical time |
| --- | --- | --- | --- | --- |
| Claude Haiku alone | 3 of 3 | 10 of 10 | 10 | 23 s |
| Haiku, reviewed by Claude Sonnet | 3 of 3 | 10 of 10 | 66 | 54 s |
| Haiku, reviewed by Gemini Neon (agy) | 3 of 3 | 10 of 10 | 70 | 120 s |

**For a small bug with a clear request, use one agent.** A team gave the same result for about seven times the turns.

The one difference showed where the request left something out. In `reminder`, the hour can come twice or not at all when
clocks change. The first hidden tests did not check that, and neither did the known fix. Haiku alone missed both, the team
with Sonnet handled one, and the team with Gemini handled both. The tests check it now, so that row was scored before they
did, and it is one bug, seen afterwards. It suggests where a second opinion may pay, and proves nothing.

The same day we swapped the builder instead: Haiku plans and reviews, Codex (its default model, GPT-6.3-Astra) or Gemini
Neon builds. On `shares` both were right. On `reminder` Codex was right after one extra build, and the team with Gemini
missed the hour that does not come. That is two bugs, once each: it shows both setups work, not which builds better.

## What this does not say

- The ten requests spell out their corners. That makes the tests fair, and the bugs easier than real ones.
- Everything is one small file. Large changes, unclear requests and unfamiliar code are not tested here.
- One run per team and bug is enough to see that a team is not needed here, not to rank teams.
- pi was not in these rounds.
