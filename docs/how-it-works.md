# How it works

## One solve

```mermaid
flowchart TB
    You(["You: solve 'problem'"])
    subgraph Core["core/swarm.py, on your machine"]
        Flow["flow: discuss, plan, build, check, review"]
        Tree["git worktree: a copy at your last commit"]
    end
    Board[("Board: .agent/comm, one file per message")]
    Lead["Lead: proposes, then writes the plan"]
    Builder["Builder: edits files in the worktree"]
    Reviewer["Reviewer: checks the plan and the diff"]
    Omni["Omnigent server, optional: keeps agent sessions alive"]
    View["pi: the plan, the discussion and the diff"]

    You -->|"1. problem"| Flow
    Flow -->|"2. brief"| Board
    Flow -->|"3. one turn each"| Lead
    Flow --> Builder
    Flow --> Reviewer
    Flow -.->|"--omnigent"| Omni
    Omni -.-> Lead
    Omni -.-> Builder
    Omni -.-> Reviewer
    Lead -->|"read only"| Tree
    Reviewer -->|"read only"| Tree
    Builder -->|"edits, after you approve"| Tree
    Flow -->|"4. every answer"| Board
    Board -->|"5. thread, plan, result"| View
    View --> You
    You -->|"6. approve, change, apply"| Flow
```

1. **Discuss.** The lead reads the code and proposes a fix. If something is open that only you can decide, it asks you first, once. The others try to break it: they OBJECT with an input and its wrong
   result, or AGREE and name the hardest case they tried. The lead
   writes the final plan, and anyone who objected says whether they still do. Everyone only reads in this phase.
2. **You decide.** You see the plan, open objections, and the command that will test it. Nothing is built before you
   approve. You can also say what to change.
3. **Build.** The test command runs once first, so you know whether it already failed. The builder edits the worktree.
   The tests run again. The reviewer reads the diff next to your request, word for word, marks each requirement met or not met, and answers PASS or CHANGES. A PASS with an unmet requirement counts as CHANGES. On CHANGES or a failing test the builder
   gets two more tries.
4. **You decide again.** If files changed after the review, `apply` names them and stops; ask for the change so it is reviewed, or apply it as it is with `--anyway`. You see the result, the diff, and whether tests and review passed. `apply` writes it to your
   files, uncommitted. `discard` removes the worktree and its branch.

Each agent turn is a separate one-shot command, such as `claude -p` or `pi -p`, and the whole thread so far is part of
its prompt. No session has to stay alive. With `--omnigent`, turns go to sessions on a local
[Omnigent](https://github.com/omnigent-ai) server instead, which keep their memory between turns.

## Who does what

You decide. Having three agents installed is no reason to use three. The first solve asks who should work on it, before
any agent starts, and keeps the team you pick. The choices go from small to large:

1. **One agent, no swarm.** Best for a small bug with a clear request. Nobody is started, and your request goes back into the prompt, for you to send.
   This is not saved, so the next solve asks again.
2. **A team of one kind.** One login. For Claude, a second Claude model reviews.
3. **Two kinds, split by role.** For each other agent there are two choices: yours plans and reviews while the other
   builds, or yours builds and the other reviews.
4. **Everyone.** The most opinions, and the longest wait.

The choices say who does what, never which is best. You will hear rules such as "this one plans, that one builds". They
may have been true for last season's models. Check them against your own `stats`, and ask again when a model changes.

Answer with a number, a name such as `claude`, or your own `lead,builder,reviewer`, for example
`claude:opus,claude:haiku,pi`. `/swarm team` changes it, and `/swarm team auto` makes the next solve ask again. A solve
started by a script, and `demo`, do not ask: they use up to three of the agents that are installed.

For a small bug with a clear request, you probably do not need a team: in [our first comparison](../bench/README.md), one
agent alone was right as often, with far fewer turns. A team is for when the request leaves things open, or being wrong is
expensive.

Which team is best is a question for your own record, not for us. Start small, and add an agent when the record shows it
helps. `/swarm stats` compares teams by how often the first build was right and you did not send it back. For a fair
comparison, give two teams the same problem.

Two agents can still be one model: pi and Antigravity also run Claude models. When the builder and the reviewer share
one, `team`, `doctor` and the plan say so. It is a note, and nothing is blocked.

## The blameless retro

When a build is sent back, by the review or by you, the lead gets one more short turn. It is given the facts from the
record and asked what about the way of working let it happen, never which agent is at fault. It may suggest one lesson:

- **For the team**, the lead, the builder or the reviewer: how they work. These go with the team into every repository.
- **For the project**: a lasting fact about the code or what you want. These stay with that repository.

Nothing is learned without you. `/swarm learn` keeps the lesson, and doing nothing leaves it out; the
[usage guide](usage.md#workflow-8-learn-from-a-run-that-went-wrong) lists the choices. Kept lessons are given to the
agents they are for on every turn. They are plain text files in `~/.config/agent-comm/lessons/`, at most 20 each, and
yours to edit. They are not in the repository, so a project you clone cannot bring its own. A run without trouble has no
retro and costs nothing extra.

## The record

Every turn is noted with the agent, its model, the job, the seconds it took and whether it worked. Every review is noted
with its verdict and the test result. `/swarm stats` adds them up for all repositories on this machine. It stays on this
machine, and it cannot tell what a turn cost, because the agents do not say. An agent that has done few runs has no record
worth comparing yet, and the output says that too.

## The live view

`python3 -B core/swarm.py watch` is the same screen in any terminal: the runs here, what the agents are doing, the plan,
the checklist, the discussion and the diff, and a key for each thing you can do now. It updates by itself, sends a
desktop notice when a run needs you, and acts only through swarm.py. With `--window` it opens beside your agent, in a
tmux split or a new terminal window, and returns at once. This is how Antigravity, which cannot draw a screen of its
own for a plugin, gets the same view as the Claude pane and the pi screen.

## The dashboard

`python3 -B core/swarm.py dashboard` serves one web page for this repository: every solve with its plan, checklist,
diff and discussion, every plain board topic, and buttons for what can be done now. Claude Code, pi and Antigravity
open it with their own dashboard command. It is the same view, so you can start in one tool and finish in a browser.

The buttons are not the page's own idea. Each run reports what is possible now, such as `approve` with key `b` or `apply`
with key `a`, and why something is not possible yet. The page, the Claude pane, the pi screen and the Antigravity
commands all draw that one list, so they cannot drift apart, and the server refuses any action the run does not offer
at that moment.

## Plain board topics

Not every thread is a solve. Agents can also talk on a plain topic, for example when one asks another to look at a
log. Those topics are listed next to the solves, and you can read them, answer and mark a post as seen.

## The board

Every message is a file. Any agent that can read and write files can take part, and you can always see what was said.
[core/PROTOCOL.md](../core/PROTOCOL.md) describes the format.
