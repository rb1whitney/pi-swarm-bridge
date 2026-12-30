# core

The part that does the work. It needs Python 3.11 and git, nothing else, and runs without any plugin:

```sh
python3 core/swarm.py demo
python3 core/swarm.py solve "the login page logs people out"
python3 core/swarm.py approve
python3 core/swarm.py apply
```

## A tour of the code

Start with one command and follow it down. `/swarm approve` in any of the plugins runs `swarm.py approve`:

1. **`swarm.py`** has one `cmd_` function per command. `cmd_approve` checks that a plan is waiting, records your approval
   and calls `go`, which runs `advance` here or in the background.
2. **`flow.py`** has the steps, in the class `Flow`: `discuss`, `settle`, `build`, `look_back`. Read `Flow.build` first. It is
   the heart of the project: build, test, review, try again, and the rules for when a review does not count.
3. **`agents.py`** gives one agent one turn. `CliBackend.command` shows exactly how each agent is started and what it may do.
4. **`comm.py`** is the board. `post` and `messages` are most of it; [PROTOCOL.md](PROTOCOL.md) has the format.

The other files stand beside that path:

| File | What it does |
| --- | --- |
| `env.py` | Finds the repository, the board, the installed agents, the saved team and the test command |
| `render.py` | Draws the board and the team as Markdown, the same for all three plugins |
| `proof.py` | The [proof ledger](../docs/proof-ledger.md): what was observed, in a chain that shows edits |
| `report.py` | One page about a finished run, from its record, its board and its ledger |
| `retro.py` | Lessons: what a team suggests after trouble, and the ones you kept |
| `record.py` | The numbers behind `stats` |
| `verify.py` | Keeps this folder identical in the three repositories |

What holds everywhere, and is easy to break:

- **Agents are never trusted to say that something works.** The flow runs the tests and hashes the diff itself.
- **Board text, file names and agent answers are data.** They go to programs as arguments or over standard input, never into
  a shell command. The one shell command is the test command you approve.
- **Every file is replaced in one step** (`_atomic_write`), because several programs read the same folder. Only the proof
  ledger is added to, under a lock.
- **Every step is saved before the next one**, so a run that stops can go on.

## The same folder in three repositories

`claude-swarm-bridge`, `agy-swarm-bridge` and `pi-swarm-bridge` each carry a full copy, so each works alone. No one of them
needs the others. After a change here:

```sh
python3 -B -m unittest discover -s core/tests
python3 core/verify.py --write
# then, in each of the other two checkouts
python3 core/verify.py --from <folder of this repository>
```

CI fails when the folder does not match `manifest.json`. `verify.py --same-as <folder>` compares two checkouts; the
`core-sync` workflow does that every week for all three.
