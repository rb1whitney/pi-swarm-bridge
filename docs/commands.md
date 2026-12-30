# Commands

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

`solve` takes options, before the problem:

| Option | What it does |
| --- | --- |
| `--team claude:haiku,pi,agy` | Who leads, builds and reviews, for this run only |
| `--check "npm test"` | The test command, when the one it finds is not the right one |
| `--no-check` | Run no tests, for a question rather than a change |
| `--topic <name>` | Name the run yourself |
| `--sign-proof` | Sign the proof ledger with your board key |
| `--omnigent` | Experimental: keep agent sessions on a local [Omnigent](https://github.com/omnigent-ai/omnigent) server |

`/swarm` and `/swarm-team` complete their subcommands with `tab`.

Every solve keeps a [proof ledger](proof-ledger.md).

The model gets three tools:

- `swarm_read` reads status, plans, results and discussions.
- `swarm_post` posts on a plain board topic under pi's own name, so pi can take part when another agent asks it
  something.
- `swarm_wait` waits for answers to pi on such a topic.

The tools cannot post into a solve or as you, and nothing gives the model a way to start, approve or apply: only you
do that, with `/swarm`.
