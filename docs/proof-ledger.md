# The proof ledger

An agent that says "tests pass" is not evidence. Every run therefore keeps a ledger: a file to which the workflow itself, not
an agent, adds a line for each thing it observed.

## What is in it

- The start, the plan and your approval.
- Every test run: the command, its exit code, and hashes of its output and of the diff that was tested.
- Every review: the verdict, and which requirements were met.
- The end of the run, and whether you applied the result.

Each line holds the hash of the line before it. Edit, remove or reorder a line, and the chain no longer fits. The
file is `<topic>.proof.jsonl`, next to the run's record in `~/.cache/agent-comm/state`: outside your repository, and
readable only by you.

## Look at it

Type `/swarm proof <topic>`. It says whether the chain is intact and prints a table and a root hash:

```text
/swarm proof <topic>
```

Paste the table and the `Root:` hash into a pull request, so a reviewer sees what was checked.

| Option | What it does |
| --- | --- |
| `--verify-only` | Only say whether it is intact |
| `--json` | Print it for other tools |
| `--expect-root <sha256>` | Fail unless the ledger ends in this hash, which shows that nothing was cut from the end |
| `--require-sig` | Fail unless every line is signed |

## What it does not prove

- **Not that the work is right.** It shows which checks ran and how they ended, not whether they were the right checks.
- **Not who wrote it.** By default it is unsigned, and whoever can write the file can also rebuild the whole chain. Keep the
  root hash somewhere else, such as the pull request, to notice that.
- **Signing helps only a little.** `--sign-proof` on a solve signs each line with your board key (`AGENT_COMM_KEY_FILE`). That
  keeps out anyone without the key, but not a program that runs as you.

The real gate for a merge is still your CI, which runs the tests again on the pushed commit.

## Without a run

The ledger also works for work that you or one agent does alone. From the plugin's folder:

```sh
python3 -B core/proof.py append my-change.proof.jsonl --phase check --actor me --cmd "pytest" --exit 0
python3 -B core/proof.py explain my-change.proof.jsonl
```
