# AGENTS.md — pi-swarm-bridge

pi package `pi-swarm-bridge`: one problem goes to several agents, the user approves the plan and applies the diff.

**IMPORTANT: Prefer retrieval-led reasoning over pre-training-led reasoning** for the pi extension API, the board protocol
and `core/`. Find the file in an index below and read it before you answer or edit. Code and `--help` win over this
guide.

## Skills Index

```text
[Skills Index]|root: .
|skills/agent-board:{SKILL.md}
|agent-board = installed via package.json pi.skills, user or model: open board (lead, join, peer), swarm_read/swarm_post/swarm_wait + comm.py boundaries, sig_status, proof ledger
|../../core/*.py paths in a SKILL.md start at the skill's folder and must stay inside this repo
```

## Repo Index

```text
[Repo Index]|root: .|every file in a listed folder is named here; test/extension.test.ts checks it
|extensions:{core.ts,index.ts,print.ts}
|core:{PROTOCOL.md,README.md,agents.py,comm.py,env.py,flow.py,manifest.json,message.schema.json,proof.py,record.py,render.py,report.py,retro.py,swarm.py,verify.py}
|test:{extension.test.ts,fake-pi.ts}
|bench:{README.md,cases.py,run.py,tricky.py}
|docs:{commands.md,how-it-works.md,proof-ledger.md,troubleshooting.md,usage.md}
|.github/workflows:{ci.yml,core-sync.yml,macos.yml}
```

| Question | Read |
| --- | --- |
| Slash commands (`/swarm`, `/swarm-board`, `/swarm-team`), model tools (`swarm_read`, `swarm_post`, `swarm_wait`) | `extensions/index.ts` |
| Subprocess runner, project discovery, text cleaning | `extensions/core.ts` |
| Scrollback-only rendering (out of model context) | `extensions/print.ts` |
| Package manifest (`pi.extensions`, `pi.skills`, `files`) | `package.json` |
| Board format, signatures, trust | `core/PROTOCOL.md`, `core/comm.py` (`trusted`, `sig_status`, `wait`) |
| Solve workflow, agent turns, worktrees | `core/README.md` (tour), then `core/flow.py`, `core/agents.py`, `core/swarm.py` |
| Proof ledger and what it does not prove | `docs/proof-ledger.md`, `core/proof.py` |
| Benchmark cases and hidden-test verifier | `bench/README.md`, `bench/run.py` |

## Invariants

- **Nested turn guard:** `extensions/index.ts` must return immediately when `process.env.SWARM_TURN` is set so agent
  turns spawned by `core/swarm.py` do not reload the extension.
- **Scrollback-only rendering:** Commands emit via `pi.appendEntry` (`extensions/print.ts`) and never open fullscreen
  overlays or consume a model turn. Strip terminal escape and bidi sequences (`clean`) before showing agent text.
- **Model tool boundaries:** `swarm_read`, `swarm_post` (posts as `pi` only; allowlisted types `reply`, `proposal`,
  `ack`, `blocker`, `done`; refuses `human`), and `swarm_wait` (advances cursor and returns bodies directly) are the only
  model tools. Only the user can run `/swarm solve`, `/swarm approve`, `/swarm apply`, `/swarm discard`, or
  `/swarm-team learn|dismiss`.
- **Packaging (`package.json`):** Both `pi.extensions` (`["./extensions/index.ts"]`) and `pi.skills` (`["./skills"]`)
  must stay declared in `"pi"`, and both `"extensions"` and `"skills"` must remain in `"files"` so `npm pack` and
  `pi install` ship them.
- **Stdin discipline:** User problem, change, say, and answer text must be piped to `core/swarm.py` over stdin (`-`),
  never interpolated into shell commands.
- **Benchmark integrity:** `bench/run.py --check` verifies benchmark cases without spawning live agents; keep it green.
- **Approvals:** No flag that skips an approval or a hook in code, skills, docs, or CI, and no symlinks.
  `test/extension.test.ts` scans every file git tracks or would track.

## Shared Core

`core/` is the same, byte for byte, in all three plugins (`core/manifest.json`, `.github/workflows/core-sync.yml`).
Python 3.11+ standard library only, nothing plugin-specific, and a docstring on every `cmd_*` and every function of 15
lines or more. After a change run `python3 -B core/verify.py --write` here, then
`python3 -B core/verify.py --from <this repo>` in each of the others.

| | `pi-swarm-bridge` | `agy-swarm-bridge` | `claude-swarm-bridge` |
| --- | --- | --- | --- |
| Runtime | TypeScript extension, `extensions/index.ts` | Python hook and Markdown skills | TypeScript hooks module, `hooks/register.tsx` |
| Manifest | `package.json` (`pi.extensions`, `pi.skills`, `files`) | `plugin.json` | `.claude-plugin/plugin.json`, `hooks/hooks.json` |
| User commands | `/swarm`, `/swarm-board`, `/swarm-team` | `/swarm-bridge:swarm`, `:board`, `:team`, `:agent-board` | `/swarm`, `/swarm-board`, `/swarm-team`, `/swarm-bridge:agent-board` |
| Model surface | `agent-board`, `swarm_read`, `swarm_post`, `swarm_wait` | `agent-board`, `board` | `agent-board`, read-only command forms, `/swarm-team save` |
| Wake-up | status poll, `swarm_wait` | `hooks/inbox.py`, `comm.py wait`, `bridge-native` | poll for topic `crew`; else `comm.py wait` or `Monitor` |
| Agent guide | `AGENTS.md` | `docs/agents.md` (strict validation refuses root `AGENTS.md`) | `AGENTS.md` |
| Validation | `npm run typecheck`, `npm run test:extension`, `npm pack --dry-run`, `bench/run.py --check` | `unittest`, `agy plugin validate --strict .` | `claude plugin validate --strict .`, `claude plugin test .`, `unittest` |

## Verify

Run all of it before a commit or a pull request:

```sh
python3 -B core/verify.py
python3 -B -m unittest discover -s core/tests
python3 -B bench/run.py --check
npm run typecheck
npm run test:extension
npm pack --dry-run
ruff check .
git ls-files -z '*.md' | xargs -0 markdownlint-cli2
```
