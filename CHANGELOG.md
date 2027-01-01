# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

- Added the installed `agent-board` skill (`pi.skills: ["./skills"]`) exposing open-board cross-harness coordination (`lead`/`join`/`peer` via `swarm_read`/`swarm_post`/`swarm_wait` and `core/comm.py`), rich board inspection/reports, and the hash-chained proof ledger (`core/proof.py`), plus `AGENTS.md`.
- The reviewer gets everything you posted after the request in numbered parts and rules on each. The result and the report
  name the parts it did not rule on.
- With several repositories, the links to `node_modules` and `.venv` that a run makes are no longer part of its result.
- A result names the binary files that the reviewer could not read. `apply` stops at links that lead out of the repository,
  records the hash of what it applied, and takes back earlier repositories when a later one fails.
- A reply from the board is posted in your name, so that agents treat it as your words.
- `--omnigent` uses its session for building only; reading turns are direct, read-only commands.
- Looking for the test command starts nothing from the project folder.
- The README is shorter. All commands are now in `docs/commands.md` and the proof ledger has its own page. `core/README.md` has a tour of the code,
  and long functions say what they do and why. The guide names `/swarm-team doctor`, `set` and `stats`, which had moved.
- `/swarm-board <topic> report` prints and saves one page about a run: what was disputed, sent back, proven and left open.
  It is made of quotes and recorded facts, and starts no agent.
- A suggested lesson now says what went wrong, is announced with the result and stays on the board until you keep, edit or
  dismiss it. `/swarm-team dismiss` is new, and the printed command to keep a lesson works.
- `/swarm <problem>` works without `solve`. A mistyped command asks what you meant and starts nobody.
- A solve started outside a project keeps your request; `/swarm --in <folder>` starts it there, without a restart.
- `/swarm --repo <folder>`, once per repository, runs one solve across all of them.
- Everything prints pure inline in scrollback via `core/render.py` and `extensions/print.ts` (out of model context).
  The fullscreen overlay (`extensions/view.ts`), `watch` terminal view, and local web `dashboard` have been removed.
- `/board` is now `/swarm-board` (list, `<#|topic>`, `diff`, `say <msg>`, `all`). Team, preset, retro, lesson, model,
  stats, and doctor commands moved to `/swarm-team`.
- `/swarm discard` requires running the command twice to confirm.
- A command without a name no longer picks the newest run when several fit.
- Starting work with uncommitted changes warns that they are not part of the run.
- The first solve shows your agents and their models, offers a few ways to start and asks who should work on it, before
  any agent starts. It used to include every agent that was installed. `none` means no swarm. `stats` compares teams.
- `demo` always asks who should work on it, and starts with teams led by the agent you are in, whatever team is saved.
  The answer is for that demo only. A solve started
  from the live view or the dashboard asks as well.
- Codex can be in a team, as `codex` or `codex:model`. The question says so when it is billed per use.
- The others now try to break the lead's proposal and must show the input that does it, instead of giving an opinion.
- `bench/`: thirteen bugs with hidden tests, to compare teams with one agent alone, and what the first rounds showed.
- The lead can ask you up to three questions before it plans, when only you can decide. `answer` sends your reply.
- A blameless retro: when the review or you send work back, the team looks at how it worked and suggests one lesson. It
  reaches the agents only if you keep it with `learn`. `retro` lists what the team has learned.
- `stats` shows how each agent has done so far: turns, time, failures, how often the review sent work back, and what you
  changed or dropped. `--json` gives every turn to other tools.
- The team question understands more answers, such as `claude only`, says what a team costs, and refuses a model the agent does
  not list. A team is saved only after it has made a plan.
- `/swarm answer`, `change` and `say` accept the run's name first, as `status` prints it.
- Lessons are shown in full before you keep them, with how far they reach. Text that hides or turns around is removed.
- Your request is kept with the run, and the agents read it from there.
- Files that agents change while they only talk are all put back. The summary names any that change again.
- `stats --json` no longer holds the run's name or the repository's path.
- A note when the builder and the reviewer run the same model, also when it is behind two different agents.

## [0.1.0] - 2026-12-22

First public release.

- Give one problem to Claude Code, pi and Antigravity together. They agree on a plan, you approve it, one builds it in a
  separate worktree, your tests run, another reviews it, and you apply the diff or drop it.
- The reviewer checks each requirement in your own words. A PASS with an unmet requirement counts as CHANGES.
- `demo` runs the whole flow on a throwaway project.
- `capabilities` lists the models each installed agent offers, and `team` sets who leads, builds and reviews.
- `doctor` checks the setup; `--live` gives each agent of your team one tiny turn.
- `watch`, a live terminal view with a key for each action, and `dashboard`, the same in a browser on this machine only.
- A view in pi with the plan, the discussion and the diff, a `swarm_read` tool for the model, and `/board <topic> say` and
  `reply` to write on a plain board topic as you.
- The shared core in `core/`, identical in claude-swarm-bridge, agy-swarm-bridge and pi-swarm-bridge.
