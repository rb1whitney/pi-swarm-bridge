# pi-swarm-bridge

**Give one problem to pi, Claude Code, Antigravity and Codex together.** They agree on a plan, you approve it, one builds it in
a separate worktree, another reviews it, and you apply the tested diff, all without leaving pi.

[![ci](https://github.com/rb1whitney/pi-swarm-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/rb1whitney/pi-swarm-bridge/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

![The swarm screen in pi, showing a plan from three agents and the keys b, c and x](assets/plan.png)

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

This makes a throwaway project with one bug and asks which of your agents should fix it, unless you have a saved team. Type `/swarm answer 1` to use
only pi, or pick another team. The agents use your own accounts. A line above the editor shows what they are
doing. After about a minute the plan opens. Press `b` to build it. A minute later the result is there: `tab` shows the
discussion and the diff, and `a` applies it. Nothing in your own repository is involved.

Then, on your own code:

```text
/swarm solve the 10% discount comes out wrong in checkout
```

The first solve shows your agents and asks who should work on it. Type a number, or `none` for no swarm.

To choose for every solve, `/swarm capabilities` lists the models each agent offers, and `/swarm team pi,claude:haiku,agy` sets the lead,
the builder and the reviewer.

Next, fix a real bug: **[the usage guide](docs/usage.md)** walks through eight workflows on a small practice project, from a
bug fix to several runs at once.

## What you see

| Where | What |
| --- | --- |
| The swarm screen (`/swarm`) | Who is working, the plan or the result, and the keys for your next step. `tab` walks through Overview, Discussion and Diff; arrows and Page Up/Down scroll. |
| Above the editor | One line with the current step, then the result once it is your turn. |
| A notification | When it is your turn. The screen opens by itself only if you are not typing or waiting for pi. |

![The Diff page of the swarm screen, showing the fix](assets/diff.png)

## Commands

| Command | What it does |
| --- | --- |
| `/swarm` | Open the swarm screen |
| `/swarm solve <problem>` | Agents discuss it and bring you a plan |
| `/swarm demo` | Watch a whole run on a throwaway project |
| `/swarm approve` | Build the plan (`b` on the screen) |
| `/swarm change <what>` | Change the plan or the result (`c`) |
| `/swarm say <remark>` | Tell working agents something (`s`) |
| `/swarm diff` | Look at the result |
| `/swarm apply` | Put the result in your files, uncommitted (`a`) |
| `/swarm discard` | Drop the run, its worktree and its branch (`x`) |
| `/swarm cancel` | Stop working agents |
| `/swarm status` | Every solve in this repository |
| `/swarm team [a,b,c\|auto]` | Show or set who leads, builds and reviews |
| `/swarm capabilities [agent]` | List the models each installed agent offers |
| `/swarm answer <text>` | Say who should work on it, or answer what the agents asked |
| `/swarm retro` | What the team has learned, and the lessons it suggests |
| `/swarm learn` | Keep a suggested lesson; every agent follows it from then on |
| `/swarm stats [--here]` | How each agent has done so far: turns, time, failures, reviews |
| `/swarm doctor` | Check the setup |
| `/swarm dashboard [--stop]` | The same view in your browser, on this machine only |
| `/board [topic]` | Read what the agents wrote |
| `/board <topic> say <text>` | Post on a plain board topic as you; `reply <id> <text>` answers one post |

`solve` takes options before the problem: `--team pi,claude:haiku,agy`, `--check "npm test"`, `--no-check`, `--omnigent`.
`/swarm` completes its subcommands with `tab`.

The keys on the screen are the ones the run offers now; one that is not possible yet is shown dim with the reason.

The model gets three tools:

- `swarm_read` reads status, plans, results and discussions.
- `swarm_post` posts on a plain board topic under pi's own name, so pi can take part when another agent asks it
  something.
- `swarm_wait` waits for answers to pi on such a topic.

The tools cannot post into a solve or as you, and nothing gives the model a way to start, approve or apply: only you
do that, with `/swarm`.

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
| `/swarm team` | Picked from what is installed | Lead, builder and reviewer, as `agent[:model]`; saved for next time |
| `SWARM_TEAM` | | The same, for one shell |
| `SWARM_TURN_SECONDS` | 900 | Longest time one agent turn may take |
| `SWARM_CHECK_SECONDS` | 1800 | Longest time the test command may take |
| `AGENT_COMM_ROOT` | `.agent/comm` of the repository | Where the board lives |
| `AGENT_COMM_STATE` | `~/.cache/agent-comm/state` | Run state and patches |

pi runs with your own extensions and login, so providers such as `antigravity/...` work: `pi:antigravity/gemini-helium`.
Claude gets the `sonnet` model unless you name one.

## Troubleshooting

`/swarm doctor` checks everything and says what to fix. `/swarm doctor --live` also gives each agent of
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

## Credit

The idea comes from the swarm in Google Antigravity. Geneviève Huskens, Staff DevRel Engineer at Google DeepMind, talks
about it in [How Google DeepMind Engineers Work With Coding Agents](https://www.youtube.com/watch?v=GAsBsy2cXGk) on Beyond
Coding. This project is independent: it is not made or endorsed by Google, Anthropic or the pi project.

## License

[Apache-2.0](LICENSE)
