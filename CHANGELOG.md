# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

- The first solve asks who should work on it, before any agent starts. It used to include every agent that was
  installed. The first choice is one agent and no swarm, for small, clear bugs. `stats` compares teams.
- Codex can be in a team, as `codex` or `codex:model`. The question says so when it is billed per use.
- For every pair of agents you can choose who builds and who reviews. The choices say who does what, not which is best.
- The others now try to break the lead's proposal and must show the input that does it, instead of giving an opinion.
- `bench/`: thirteen bugs with hidden tests, to compare teams with one agent alone, and what the first rounds showed.
- The lead can ask you up to three questions before it plans, when only you can decide. `answer` sends your reply.
- A blameless retro: when the review or you send work back, the team looks at how it worked and suggests one lesson. It
  reaches the agents only if you keep it with `learn`. `retro` lists what the team has learned.
- `stats` shows how each agent has done so far: turns, time, failures, how often the review sent work back, and what you
  changed or dropped. `--json` gives every turn to other tools.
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
