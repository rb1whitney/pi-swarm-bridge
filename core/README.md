# core

The part that does the work. It needs Python 3.11 and git, nothing else, and runs without any plugin:

```sh
python3 core/swarm.py demo
python3 core/swarm.py solve "the login page logs people out"
python3 core/swarm.py approve
python3 core/swarm.py apply
```

| File | What it does |
| --- | --- |
| `swarm.py` | The commands |
| `flow.py` | The steps: discuss, plan, build, check, review |
| `agents.py` | Starts `claude`, `pi` and `agy` (or Omnigent sessions) and stops them again |
| `env.py` | Finds the repository, the board, the installed agents and the test command |
| `comm.py` | The board: one file per message. See [PROTOCOL.md](PROTOCOL.md) |
| `verify.py` | Keeps this folder identical in the three repositories |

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
