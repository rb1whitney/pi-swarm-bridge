#!/usr/bin/env python3
"""Give the same bugs to different teams and count what hidden tests say about the result.

    python3 bench/run.py --check                      the cases themselves: the bug fails, a known fix passes
    python3 bench/run.py claude:haiku claude:haiku,claude:haiku,agy --runs 3

One agent alone (no comma) gets the request and edits the files, nothing more. A team goes through a whole solve. Every
run has its own folder, board and settings. It uses your logins and your quota,
and it runs the code the agents write, as you and without a sandbox.
"""

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SWARM = HERE.parent / "core" / "swarm.py"
sys.path[:0] = [str(HERE), str(HERE.parent / "core")]
import agents  # noqa: E402
import env  # noqa: E402
from cases import CASES  # noqa: E402
from tricky import TRICKY  # noqa: E402

CASES = {**CASES, **TRICKY}

CHECK = "python3 -m unittest discover -s tests"
CLEAN = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def sh(cmd, cwd, **more):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL, **more)


def make(case, folder):
    for name, text in case["files"].items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    sh(["git", "init", "-q", "-b", "main"], folder)
    sh(["git", "add", "."], folder)
    sh(["git", "-c", "user.name=bench", "-c", "user.email=bench@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "base"], folder)


def judge(case, folder):
    """The hidden tests, run from outside the project so no agent ever saw them: (all right, failing tests)."""
    with tempfile.TemporaryDirectory(prefix="bench-hidden-") as tmp:
        (Path(tmp) / "test_hidden.py").write_text(case["hidden"], encoding="utf-8")
        r = sh([sys.executable, "-B", "-m", "unittest", "-v", "test_hidden"], tmp, timeout=60,
               env={**{k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}, "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONPATH": f"{tmp}{os.pathsep}{folder}"})
    bad = [line.split()[0] for line in r.stderr.splitlines() if line.endswith(("... FAIL", "... ERROR"))]
    return r.returncode == 0, bad


def alone(spec, case, folder):
    kind, _, model = spec.partition(":")
    member = {"name": f"{kind}-alone", "kind": kind, "model": model or None}
    agents.CliBackend().turn(member, f"{case['request']}\n\nFix it in this folder, with tests. The tests run with: "
                             f"{CHECK}", folder, True, seconds=300)
    return folder, {"turns": 1, "builds": 1, "claimed": True}


def team(spec, case, folder, home):
    settings = {**CLEAN, "AGENT_COMM_STATE": str(home / "state"), "AGENT_COMM_ROOT": str(home / "board"),
                "SWARM_CONFIG": str(home / "swarm.json"), "AGENT_COMM_KEY_FILE": str(home / "none.key")}

    def core(*args):
        return sh([sys.executable, "-B", str(SWARM), *args], folder, env=settings, timeout=900)

    def state():
        return json.loads((home / "state" / "swarm" / "solve" / "b1.json").read_text(encoding="utf-8"))

    said = [core("solve", "--topic", "b1", "--team", spec, "--check", CHECK, case["request"])]
    asked = state()["phase"] == "asking"
    if asked:
        said.append(core("answer", "b1", "You decide. The request says everything there is to say."))
    said.append(core("approve", "b1"))
    s = state()
    if s["phase"] != "done":
        raise RuntimeError(f"{s['phase']}: {s.get('error') or said[-1].stderr[-300:]}")
    return Path(s["worktree"]), {
        "turns": len(s["turns"]), "builds": s["attempts"], "asked": asked, "objected": s["opinions"]["objected"],
        "claimed": s["review"] == "PASS" and s["check_exit"] == 0, "failed_turns": sum(t["outcome"] != "ok"
                                                                                       for t in s["turns"])}


def one(spec, name, number, out):
    home = out / f"{name}-{number}-{spec.replace(':', '_').replace(',', '+').replace('/', '_')}"
    folder = home / "project"
    folder.mkdir(parents=True)
    case, began = CASES[name], time.time()
    make(case, folder)
    row = {"team": spec, "case": name, "run": number}
    try:
        result, facts = team(spec, case, folder, home) if "," in spec else alone(spec, case, folder)
        row.update(facts, seconds=round(time.time() - began))
        row["right"], row["wrong"] = judge(case, result)
    except Exception as exc:  # one broken run is a result too, and must not end the others
        row.update(error=str(exc)[:300], seconds=round(time.time() - began))
    with open(out / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    print(f"{row['seconds']:>4}s  {name:<9} {spec:<45} "
          f"{row.get('error') or ('right' if row['right'] else 'WRONG: ' + ', '.join(row['wrong']))}", flush=True)
    return row


def check_cases():
    ok = True
    for name, case in CASES.items():
        with tempfile.TemporaryDirectory(prefix="bench-") as tmp:
            folder = Path(tmp)
            make(case, folder)
            visible = sh(["sh", "-c", CHECK], folder, env=CLEAN).returncode == 0
            before, wrong = judge(case, folder)
            (folder / "app.py").write_text(case["fix"], encoding="utf-8")
            after, left = judge(case, folder)
        good = visible and not before and after
        ok &= good
        print(f"{'ok  ' if good else 'BAD '} {name}: visible tests {'pass' if visible else 'FAIL'}, the bug fails "
              f"{len(wrong)} hidden tests, the known fix fails {len(left)} {left or ''}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("teams", nargs="*", help="agent[:model], or lead,builder,reviewer")
    ap.add_argument("--runs", type=int, default=1, help="how often each team gets each bug (default: 1)")
    ap.add_argument("--case", action="append", choices=list(CASES), help="only this bug; can be repeated")
    ap.add_argument("--tricky", action="store_true", help="only the ten with odd corners")
    ap.add_argument("--jobs", type=int, default=3, help="runs at the same time (default: 3)")
    ap.add_argument("--check", action="store_true", help="only check the cases; starts no agent")
    args = ap.parse_args()
    if args.check:
        return 0 if check_cases() else 1
    if not args.teams:
        ap.error("name at least one team")
    for spec in args.teams:
        env.parse_team(spec if "," in spec else f"{spec},{spec}")
    out = Path(tempfile.mkdtemp(prefix="swarm-bench-"))
    print(f"Results in {out}\n")
    # Every team gets a bug before the next bug starts, so a slow hour hits all of them.
    names = args.case or (TRICKY if args.tricky else CASES)
    jobs = [(t, c, n) for n in range(1, args.runs + 1) for c in names for t in args.teams]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(lambda j: one(*j, out), jobs))
    print(f"\n{'Team':<45} Right  Said ready but wrong  Extra builds  Turns  Typical time")
    for spec in args.teams:
        mine = [r for r in rows if r["team"] == spec]
        done = [r for r in mine if "error" not in r]
        took = sorted(r["seconds"] for r in done)
        print(f"{spec:<45} {sum(r['right'] for r in done)}/{len(mine)}    "
              f"{sum(r['claimed'] and not r['right'] for r in done):<21} "
              f"{sum(r['builds'] - 1 for r in done):<13} {sum(r['turns'] for r in done):<6} "
              f"{f'{took[len(took) // 2]}s' if took else '-'}")
    if len(jobs) < 30 * len(args.teams):
        print("\nA small sample: it can show that something is broken, not which team is better.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
