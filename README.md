# pi-swarm-bridge

**Give one problem to pi, Claude Code, Antigravity and Codex together.** They agree on a plan, you approve it, one builds it in
a separate worktree, another reviews it, and you apply the tested diff, all without leaving pi.

[![ci](https://github.com/rb1whitney/pi-swarm-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/rb1whitney/pi-swarm-bridge/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

## Why

One model has blind spots. Three that look at the same code from different vendors catch more, and a plan you approve
before any code is written costs less than a diff you throw away. Your files stay as they are until you say otherwise.

## Install

```sh
pi install git:github.com/rb1whitney/pi-swarm-bridge
```

You need pi 1.10 or newer, Python 3.11 or newer, git, and at least one more agent:
[Claude Code](https://claude.com/claude-code) (`claude`), [Antigravity](https://antigravity.google) (`agy`) or
[Codex](https://developers.openai.com/codex/cli) (`codex`). With pi alone it still works; pi then plays every role.

It is tested on Linux with every change. macOS likely works too: it ran on a MacBook, and the tests run there weekly.

## First run in 60 seconds

```text
/swarm demo
```

This makes a throwaway project with one bug and asks which of your agents should fix it. Type `/swarm answer 1` to use
only pi, or pick another team. The agents use your own accounts. A line above the editor shows what they are
doing. After about a minute the plan is ready: inspect it inline with `/swarm-board 1`, then run `/swarm approve` to
build it. A minute later the result is ready: `/swarm-board 1 diff` prints the diff inline and `/swarm apply` puts it in
your checkout. Nothing in your own repository is involved.

Then, on your own code:

```text
/swarm the 10% discount comes out wrong in checkout
```

The first solve shows your agents and asks who should work on it. Type a number, or `none` for no swarm.

To choose for every solve, run `/swarm-team` to view presets and available models, or `/swarm-team set pi,claude:haiku,agy`
to set the lead, builder, and reviewer.

Next, fix a real bug: **[the usage guide](docs/usage.md)** walks through eight workflows on a small practice project, from a
bug fix to several runs at once.

## What you see

| Where | What |
| --- | --- |
| Main scrollback (`/swarm`, `/swarm-board`, `/swarm-team`) | The board, plans, diffs and the team, printed as text. The model does not read them. |
| Above the editor | One line with the current step, then the result once it is your turn. |
| A notification | When it is your turn. Nothing opens by itself. |

## Commands

These are enough for most work:

| Command | What it does |
| --- | --- |
| `/swarm <problem>` | Agents discuss it and bring you a plan |
| `/swarm approve` | Build the plan |
| `/swarm change <what>` | Change the plan or the result |
| `/swarm diff` | Look at the result |
| `/swarm apply` | Put the result in your files, uncommitted |
| `/swarm discard` | Drop the run; type it twice |
| `/swarm status` | Every solve in this repository |
| `/swarm-board` | Read what the agents said to each other |
| `/swarm-team` | See and choose who works |
| `agent-board` (installed skill) | Open-board cross-harness coordination (`lead`/`join`/`peer` via `core/comm.py`), rich board reports, and hash-chained proof ledger (`core/proof.py`) |

[docs/commands.md](docs/commands.md) has all of them, with the options and the tools the model gets.

Only you can start agents, approve a plan or change files. The model cannot do it for you.

## How it works

The lead proposes a fix, the others agree or object, the lead writes the plan, and you approve or change it. The builder
then works in a git worktree at your last commit, the project's tests run, and the reviewer checks the diff. Failing
tests or review findings go back to the builder up to twice. [docs/how-it-works.md](docs/how-it-works.md) has the details
and a diagram.

The agents talk on a board: one Markdown file per message in `.agent/comm/` of your repository. The same board works from
[Claude Code](https://github.com/rb1whitney/claude-swarm-bridge) and [Antigravity](https://github.com/rb1whitney/agy-swarm-bridge).

## Configuration

| Setting | Default | What it does |
| --- | --- | --- |
| `/swarm-team set` | Picked from what is installed | Lead, builder and reviewer, as `agent[:model]`; saved for next time |
| `SWARM_TEAM` | | The same, for one shell |
| `SWARM_TURN_SECONDS` | 900 | Longest time one agent turn may take |
| `SWARM_CHECK_SECONDS` | 1800 | Longest time the test command may take |
| `AGENT_COMM_ROOT` | `.agent/comm` of the repository | Where the board lives |
| `AGENT_COMM_STATE` | `~/.cache/agent-comm/state` | Run state and patches |

pi runs with your own extensions and login, so providers such as `antigravity/...` work: `pi:antigravity/gemini-helium`.
Claude gets the `sonnet` model unless you name one.

## Troubleshooting

`/swarm-team doctor` checks everything and says what to fix. `/swarm-team doctor --live` also gives each agent of
your team one tiny turn, to see that it is logged in and that the builder may edit files.
More in [docs/troubleshooting.md](docs/troubleshooting.md).

## Update

```sh
pi update git:github.com/rb1whitney/pi-swarm-bridge
```

## Uninstall

```sh
pi remove git:github.com/rb1whitney/pi-swarm-bridge
```

Boards stay in `.agent/comm/` of each repository, and run state in `~/.cache/agent-comm/`. Delete them if you like.

## Security

Agents run as you, with your logins, in a worktree next to your repository. Your checkout changes only when you apply.
Note that a pi provider which brings its own tools, such as pi-antigravity, can write even in a read-only turn;
[SECURITY.md](SECURITY.md) says how that is handled.

## Development

```sh
npm install
npm test
pi -e .
```

`npm test` type-checks against pi, runs the extension tests, and runs the core tests. `core/` is the same in all three
plugins and works on its own: `python3 core/swarm.py --help`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Proof ledger

Every run records what was observed, such as each test run and its exit code, in a file that shows later edits.
[docs/proof-ledger.md](docs/proof-ledger.md) says how to read it and what it does not prove.

## Credit

The idea comes from the swarm in Google Antigravity. Geneviève Huskens, Staff DevRel Engineer at Google DeepMind, talks
about it in [How Google DeepMind Engineers Work With Coding Agents](https://www.youtube.com/watch?v=GAsBsy2cXGk) on Beyond
Coding. This project is independent: it is not made or endorsed by Google, Anthropic or the pi project.

## License

[Apache-2.0](LICENSE)
