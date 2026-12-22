"""What the runs on this machine say about each agent: turns, time, failures, reviews, and what the user did next."""

import hashlib
import statistics

import env

FEW = 10  # finished runs below which numbers are a story, not a comparison
JOBS = ("talk", "build", "review", "retro")


def pack(state):
    """One run for other tools, without the problem, the plan or any code. The run's name has words of the problem in
    it, and the repository's path says who and what, so both are only a mark that tells one from another."""
    marks = {k: hashlib.sha256(str(state.get(k)).encode()).hexdigest()[:10] for k in ("topic", "repo")}
    keys = ("started", "phase", "check_before", "check_exit", "review", "attempts")
    return {**marks, **{k: state.get(k) for k in keys}, "demo": bool(state.get("demo")),
            "team": [{k: m[k] for k in ("name", "kind", "model", "role")} for m in state["team"]],
            "turns": state["turns"], "rounds": state.get("rounds", []), "changes": state.get("changes", []),
            **{k: state.get(k) for k in ("asked", "opinions", "lessons_used")}}


def label(turn):
    return turn["kind"] + (f":{turn['model']}" if turn["model"] else "")


def span(seconds):
    return f"{seconds:.0f}s" if seconds < 100 else f"{seconds / 60:.0f}m"


def count(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def table(states):
    """One row per agent, model and job, because a good reviewer may be a slow builder."""
    turns = {}
    for state in states:
        for turn in state["turns"]:
            turns.setdefault((label(turn), turn["job"]), []).append(turn)
    rows = [("Agent", "Job", "Turns", "Failed", "Typical", "Longest")]
    for (who, job), found in sorted(turns.items(), key=lambda kv: (JOBS.index(kv[0][1]), kv[0][0])):
        took = [t["seconds"] for t in found if t["outcome"] == "ok"]
        bad = sum(t["outcome"] in ("failed", "timeout", "no_edit") for t in found)
        rows.append((who, job, str(len(found)), str(bad),
                     span(statistics.median(took)) if took else "-", span(max(took)) if took else "-"))
    wide = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return ["  ".join(cell.ljust(w) for cell, w in zip(row, wide, strict=True)).rstrip() for row in rows]


def reviews(states):
    """Whether the review is a gate: how often it sent work back, and what happened to what it let through."""
    rounds = [r for s in states for r in s.get("rounds", [])]
    if not rounds:
        return []
    back = [r for r in rounds if r["review"] == "CHANGES"]
    lines = [f"Reviews: {len(rounds)}, {len(back)} sent back"
             + (f", {sum(r['check_exit'] == 0 for r in back)} of those with passing tests" if back else "")]
    slipped = sum(r["review"] == "PASS" and r["check_exit"] not in (0, None) for r in rounds)
    if slipped:
        lines.append(f"Passed by the reviewer with failing tests: {slipped}")
    first = [s["rounds"][0] for s in states if s.get("rounds")]
    good = sum(r["review"] == "PASS" and r["check_exit"] in (0, None) for r in first)
    lines.append(f"Right on the first build: {good} of {len(first)}")
    if len(rounds) >= FEW and not back:
        lines.append("The review has never sent anything back. Either the work is good, or the review adds nothing.")
    return lines


def by_team(states):
    """{team: (finished runs, right on the first build)}. The only fair answer to who should be on it."""
    found = {}
    for state in states:
        if state.get("rounds"):
            first = state["rounds"][0]
            runs, good = found.get(env.spec(state["team"]), (0, 0))
            found[env.spec(state["team"])] = (runs + 1, good + (first["review"] == "PASS"
                                                              and first["check_exit"] in (0, None)
                                                              and "result" not in state.get("changes", [])))
    return found


def teams(states):
    found = by_team(states)
    if len(found) < 2:
        return []
    return ["Right on the first build, and not sent back by you, per team:",
            *(f"  {name}: {good} of {runs}" for name, (runs, good) in sorted(found.items(), key=lambda kv: -kv[1][0])),
            "Teams that got different problems are not a fair comparison; give two teams the same one to compare them."]


def team(states):
    """How the agents work together: whether they ask, whether they argue, and whether lessons help."""
    lines = []
    talks = [s["opinions"] for s in states if s.get("opinions")]
    if talks:
        calm = sum(not t["objected"] for t in talks)
        lines.append(f"Team: nobody objected to the first proposal in {calm} of {len(talks)}")
        if len(talks) >= FEW and calm == len(talks):
            lines.append("The agents have never disagreed. A second opinion that always agrees is not one.")
    asked = sum(bool(s.get("asked")) for s in states)
    if asked:
        lines.append(f"Asked you before planning: {count(asked, 'run')}")
    parts = []
    for name, used in (("without lessons", False), ("with lessons", True)):
        first = [s["rounds"][0] for s in states if s.get("rounds") and bool(s.get("lessons_used")) == used]
        good = sum(r["review"] == "PASS" and r["check_exit"] in (0, None) for r in first)
        parts.append(f"{good} of {len(first)} {name}" if first else "")
    if all(parts):
        lines.append(f"Right on the first build: {', '.join(parts)}")
    return lines


def yours(states):
    """The user's own decisions, the only judge here that is not an agent."""
    plans = [s for s in states if s.get("plan_id")]
    if not plans:
        return []
    built = [s for s in states if s.get("rounds")]
    by = [s.get("changes", []) for s in states]
    lines = [f"You: {count(len(plans), 'plan')}, changed {sum('plan' in c for c in by)}, "
             f"dropped {sum(s['phase'] == 'discarded' and not s.get('rounds') for s in plans)}"]
    if built:
        lines.append(f"     {count(len(built), 'result')}, applied {sum(s['phase'] == 'applied' for s in built)}, "
                     f"changed {sum('result' in c for c in by)}, "
                     f"dropped {sum(s['phase'] == 'discarded' for s in built)}")
    return lines


def report(found, demos=False):
    """(states that count, text)."""
    old = sum("turns" not in s for s in found)
    states = [s for s in found if "turns" in s and (demos or not s.get("demo"))]
    skipped = sum("turns" in s for s in found) - len(states)
    notes = []
    if skipped:
        notes.append(f"{count(skipped, 'demo run')} left out; --demos counts them.")
    if old:
        notes.append(f"{count(old, 'run')} from before this was recorded left out.")
    if not states:
        return states, "\n".join(["Nothing to count yet. Every solve from now on is recorded, on this machine only.",
                                  *notes])
    finished = sum(bool(s.get("rounds")) for s in states)
    if finished < FEW:
        some = f"Only {count(finished, 'finished run')}" if finished else "No finished run yet"
        notes.insert(0, f"{some}: too few to rank the agents.")
    head = f"{count(len(states), 'run')}, {finished} built and reviewed"
    parts = [[head], table(states), reviews(states), team(states), teams(states),
             yours(states), notes]
    return states, "\n\n".join("\n".join(p) for p in parts if p)
