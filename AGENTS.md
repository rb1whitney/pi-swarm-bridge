# AGENTS.md — pi-swarm-bridge

Guidance for coding agents working in `pi-swarm-bridge`.

## 1. Shared Core vs Plugin Boundary

`core/` is **100% unified** across `pi-swarm-bridge`, `agy-swarm-bridge`, and `claude-swarm-bridge`, enforced byte-for-byte by `core/verify.py`, `core/manifest.json`, and `.github/workflows/core-sync.yml`.

- When changing `core/`, run `python3 -B core/verify.py --write` here, then sync sibling repos with `python3 -B core/verify.py --from <path-to-this-repo>`.
- Keep plugin-specific behavior out of `core/`. `core/` uses Python 3.11+ stdlib only.
- Every `cmd_*` function and every function >= 15 lines in `core/` must have a docstring (`core/tests/test_documented.py`).

## 2. Three-Plugin Architecture Matrix

| Dimension | `pi-swarm-bridge` (this repo) | `agy-swarm-bridge` | `claude-swarm-bridge` |
| --- | --- | --- | --- |
| Runtime | TypeScript pi extension (`extensions/index.ts`, `core.ts`, `print.ts`) | Python hooks + Markdown skills (no Node/TS) | TypeScript/TSX plugin (`hooks/register.tsx`) |
| Manifest | `package.json` (`pi.extensions` + `pi.skills`, `"files"` array) | `plugin.json` (`antigravity.google/schemas/v1/plugin.json`) | `.claude-plugin/plugin.json` + `hooks/hooks.json` |
| User Commands | `/swarm`, `/swarm-board`, `/swarm-team` | `/swarm-bridge:swarm`, `/swarm-bridge:board`, `/swarm-bridge:team`, `/swarm-bridge:agent-board` | `/swarm`, `/swarm-board`, `/swarm-team`, `/swarm-bridge:agent-board` |
| Installed Skills | `skills/agent-board` | `skills/swarm`, `skills/board`, `skills/team`, `skills/agent-board` | `skills/agent-board` |
| Model Surface | `swarm_read`, `swarm_post`, `swarm_wait` tools + `agent-board` skill | `board` (read-only) + `agent-board` skill; `swarm`/`team` user-only | `agent-board` skill + read-only command forms and `/swarm-team save`; rest refused by origin |
| Wake / Inbox | `setInterval` poll + status line + `swarm_wait` | `hooks/inbox.py` + background `comm.py wait` + `bridge-native` | Clock poll + toast; wakes sessions for `crew` workers only; other topics via background `comm.py wait` or Monitor |
| Validation | `npm run typecheck`, `npm run test:extension`, `npm pack --dry-run`, `bench/run.py --check` | `unittest` (`tests/` + `core/tests/`), `agy plugin validate --strict .` | `claude plugin validate .`, `claude plugin test .` |

## 3. `pi-swarm-bridge` Specific Invariants

- **Nested turn guard:** `extensions/index.ts` must return immediately when `process.env.SWARM_TURN` is set so agent turns spawned by `core/swarm.py` do not reload the extension.
- **Scrollback-only rendering:** Commands emit via `pi.appendEntry` (`extensions/print.ts`) and never open fullscreen overlays or consume a model turn. Strip terminal escape/bidi sequences before rendering untrusted agent text.
- **Model tool boundaries:** `swarm_read`, `swarm_post`, and `swarm_wait` are the only model tools. `swarm_post` posts only under `pi`'s name with allowlisted types; only the user can run `/swarm solve`, `/swarm approve`, `/swarm apply`, `/swarm discard`, or `/swarm-team learn|dismiss`.
- **Packaging (`package.json`):** Both `pi.extensions` (`["./extensions/index.ts"]`) and `pi.skills` (`["./skills"]`) must stay declared in `"pi"`, and both `"extensions"` and `"skills"` must remain in `"files"` so `npm pack` and `pi install` include them.
- **Stdin discipline:** User problem, change, say, and answer text must be piped to `core/swarm.py` over stdin (`-`), never interpolated into shell commands.
- **Benchmark integrity:** `bench/run.py --check` verifies benchmark cases without spawning live agents; keep it green.
- **No approval-bypass flags:** Never add approval-skipping or hook-bypassing flags in code, skills, or docs.

## 4. Verification Commands

Run before committing or opening a PR:

```sh
python3 -B core/verify.py
python3 -B -m unittest discover -s core/tests -v
python3 -B bench/run.py --check
npm run typecheck
npm run test:extension
npm pack --dry-run
ruff check .
markdownlint-cli2 "**/*.md"
```
