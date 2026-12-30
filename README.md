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
| Main scrollback (`/swarm`, `/swarm-board`, `/swarm-team`) | Pure-inline Markdown tables, thread details, plans, diffs, and team summaries — zero overlays, zero screen switches, out of model context. |
| Above the editor | One line with the current step, then the result once it is your turn. |
| A notification | When it is your turn. Nothing opens by itself. |

## Commands

| Command | What it does |
| --- | --- |
| `/swarm` | Print the current plan or result inline (or list runs if several exist) |
| `/swarm <problem>` or `/swarm solve <problem>` | Agents discuss it and bring you a plan |
| `/swarm --in <folder> [problem]` | Work in another project from here on; also starts a request that was kept |
| `/swarm --repo <folder> --repo <folder> <problem>` | One solve across several repositories; name each one |
| `/swarm demo` | Watch a whole run on a throwaway project |
| `/swarm approve [--parallel]` | Build the plan (add `--parallel` for approved SPLIT workstreams) |
| `/swarm change <what>` | Change the plan or the result |
| `/swarm say <remark>` | Tell working agents something |
| `/swarm show` | Print the plan or the result inline |
| `/swarm diff` | Print the result as a diff inline |
| `/swarm apply` | Put the result in your files, uncommitted |
| `/swarm discard` | Drop the run, its worktree and its branch (run twice to confirm) |
| `/swarm cancel` | Stop working agents |
| `/swarm status` | Every solve in this repository |
| `/swarm answer <text>` | Say who should work on it, or answer what the agents asked |
| `/swarm-board [all\|#\|topic]` | Print the board list or drill into a run/thread inline |
| `/swarm-board <#\|topic> diff` | Print a run's diff inline |
| `/swarm-board <#\|topic> report` | Print one page about a run: disputes, evidence and gaps |
| `/swarm-board <#\|topic> say <text>` | Post on a thread as you and print updated posts inline |
| `/swarm-team [compose]` | Show current team, presets, and installed models inline to compose a team |
| `/swarm-team set <a,b,c>` | Save a regular team (`use`, `save`, `delete`, `list`, `auto` manage presets) |
| `/swarm-team retro \| learn \| dismiss` | View team retro lessons; keep, edit or turn down a suggested one |
| `/swarm-team capabilities \| stats \| doctor` | List agent models, track record, or check setup |

`solve` takes options before the problem: `--team pi,claude:haiku,agy`, `--check "npm test"`, `--no-check`, `--sign-proof`, `--omnigent`.
`/swarm` and `/swarm-team` complete their subcommands with `tab`.

Every solve records an in-flight SHA-256 hash-chained proof ledger (`<topic>.proof.jsonl`, unsigned by default; `--sign-proof` attaches topic-bound HMAC signatures when `AGENT_COMM_KEY_FILE` is configured). Inspect or verify it with `python3 -B core/swarm.py proof <topic> [--verify-only|--json|--require-sig|--expect-root <sha256>]`.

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

## Proof ledger

Every solve records an in-flight, append-only SHA-256 hash-chained proof ledger (`<topic>.proof.jsonl`, mode `0600`,
`O_NOFOLLOW`, `flock`-locked) outside the agent-writable worktree. It binds `start`, `plan`, `approve`, baseline and
attempt checks (`pre_check_diff_sha256` captured before checks run, in-memory `log_sha256`), `review` requirements,
`done`, and `apply` so gaps stay visible instead of being hidden behind post-hoc prose.

- **Default (unsigned):** zero key setup; detects edits, deletions, and reordering.
- **Opt-in signing (`--sign-proof`):** attaches topic-bound HMAC-SHA256 signatures using `AGENT_COMM_KEY_FILE`.
- **Inspect or verify:** `/swarm proof <topic> [--verify-only|--json|--require-sig|--expect-root <sha256>]` (or
  `python3 -B core/swarm.py proof <topic>`).
- **Solo (non-swarm) runs:** `python3 -B core/proof.py append|verify|explain <ledger.proof.jsonl>` (1-liner CLI, same
  hash chain and `--sign-root`/`--require-sig`/`--expect-root` flags).

Paste the rendered proof table and `Root: <sha256>` hash into pull requests, and pin `--expect-root <sha256>` to detect
tail truncation later. Local HMAC signing proves writer possession of `board.key` only; CI re-execution from the PR head
SHA remains the authoritative merge gate.

## Credit

The idea comes from the swarm in Google Antigravity. Geneviève Huskens, Staff DevRel Engineer at Google DeepMind, talks
about it in [How Google DeepMind Engineers Work With Coding Agents](https://www.youtube.com/watch?v=GAsBsy2cXGk) on Beyond
Coding. This project is independent: it is not made or endorsed by Google, Anthropic or the pi project.

## License

[Apache-2.0](LICENSE)
