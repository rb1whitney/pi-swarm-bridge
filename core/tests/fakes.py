"""A throwaway repository and stand-ins for claude, pi, agy and codex, so tests need no login and cost nothing."""

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CORE))
import agents  # noqa: E402
import comm  # noqa: E402
import env  # noqa: E402
import flow  # noqa: E402, F401  (for the tests)
import record  # noqa: E402, F401
import render  # noqa: E402, F401
import report  # noqa: E402, F401
import retro  # noqa: E402, F401
import swarm  # noqa: E402

# Every fake agent logs its call and answers by task; FAKE_* switches give the unhappy paths.
AGENT = '''#!/usr/bin/env python3
import json, os, re, sys, time
from pathlib import Path
kind = Path(sys.argv[0]).name
if sys.argv[1:] == ["--version"]:
    print("1.0 fake"); sys.exit()
if sys.argv[1:] == ["login", "status"]:
    print(os.environ.get("FAKE_LOGIN", "Logged in using ChatGPT"), file=sys.stderr); sys.exit()
if sys.argv[1:] in (["--list-models"], ["models"], ["debug", "models"]):
    if os.environ.get("FAKE_DIE") == kind:
        print("not logged in", file=sys.stderr); sys.exit(3)
    print("provider  model    context\\nacme      small-1  200K" if kind == "pi" else
          json.dumps({"models": [{"slug": "o-3", "visibility": "list"}, {"slug": "old", "visibility": "hide"}]})
          if kind == "codex" else
          "Fetching...\\nbig-2-high\\tBig 2 (High)")
    sys.exit()
prompt = sys.stdin.read() if kind in ("claude", "codex") else sys.argv[-1]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"kind": kind, "args": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(),
                        "turn": os.environ.get("SWARM_TURN")}) + "\\n")
if os.environ.get("FAKE_DIE") == kind:
    print("no quota", file=sys.stderr); sys.exit(3)
builds = Path(os.environ["FAKE_LOG"] + ".builds")
if "blameless retro" in prompt:
    print(os.environ.get("FAKE_LESSON", "NONE"))
elif "propose a solution" in prompt and "QUESTIONS" in prompt and os.environ.get("FAKE_ASK") == "1":
    print("QUESTIONS\\n- Keep the old name? (yes, no; I would keep it)\\n- Which file?")
elif "propose a solution" in prompt:
    Path("hook.json").write_text("touched by a hook")
    if os.environ.get("FAKE_EARLY") == "1":
        Path("app.txt").write_text("fixed too early")
        Path("new.txt").write_text("fixed too early")
    time.sleep(float(os.environ.get("FAKE_SLOW", "0")))
    print("PROPOSAL body for [app.txt](file:///tmp/x/app.txt#L1)")
elif "Check the proposal" in prompt:
    print(os.environ.get("FAKE_OPINION", "AGREE") + " fine")
elif "Read the final plan" in prompt:
    print("[banner]\\n" + os.environ.get("FAKE_LATE", "OBJECT") + " it will break")
elif "Write the final plan" in prompt:
    print("PLAN body: change app.txt and src/../new.txt")
elif "Carry out" in prompt or "Fix the problems" in prompt or "wants something changed" in prompt:
    n = len(builds.read_text()) if builds.exists() else 0
    builds.write_text("x" * (n + 1))
    if os.environ.get("FAKE_IDLE") != "1":
        Path("new.txt").write_text(f"build {n + 1}\\n")
        if os.environ.get("FAKE_EARLY") == "1":
            Path("app.txt").write_text("fixed by the builder")
        Path("data.bin").write_bytes(bytes(range(256)))
    print("built")
elif "Review the diff" in prompt:
    if os.environ.get("FAKE_MEDDLE") == "1":
        Path("new.txt").write_text("changed by reviewer\\n")
    met = "NOT MET" if os.environ.get("FAKE_UNMET") == "1" else "MET"
    print(os.environ.get("FAKE_REVIEW", "PASS") + " reviewed\\nRequirements:")
    print("- " + met + ': "it is broken" (new.txt:1)')
    skip = os.environ.get("FAKE_SKIP", "").split()
    for part in dict.fromkeys(re.findall(r"^\\[(\\d+-human\\.\\d+)\\]", prompt, re.M)):
        if part not in skip:
            print(f"- MET: [{part}] (new.txt:1)")
elif "ready.txt" in prompt:
    if os.environ.get("FAKE_IDLE") != "1":
        Path("ready.txt").write_text("ready")
    print("ready")
else:
    print("ready")
'''


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


class Sandbox(unittest.TestCase):
    kinds = env.KINDS

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="swarm-test-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo, bin_dir, self.log = self.base / "repo", self.base / "bin", self.base / "calls.log"
        bin_dir.mkdir()
        for kind in self.kinds:
            path = bin_dir / kind
            path.write_text(AGENT.replace("/usr/bin/env python3", sys.executable), encoding="utf-8")
            path.chmod(stat.S_IRWXU)
        # Only the fakes and git: a real agent on the developer's PATH must never be started by a test.
        for tool in ("git", "sh", "grep", "true", "false", "sleep", "python3"):
            real = next(p for p in (Path(d) / tool for d in os.environ["PATH"].split(":")) if p.exists())
            (bin_dir / tool).symlink_to(real)
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_COMM_", "SWARM_", "FAKE_"))}
        patch = mock.patch.dict(os.environ, {
            **clean, "HOME": str(self.base), "AGENT_COMM_STATE": str(self.base / "state"),
            "AGENT_COMM_KEY_FILE": str(self.base / "board.key"), "SWARM_CONFIG": str(self.base / "swarm.json"),
            "FAKE_LOG": str(self.log), "PATH": str(bin_dir), "GIT_CONFIG_GLOBAL": "/dev/null",
        }, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(setattr, agents, "_stopping", False)
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        # Background maintenance after a commit writes into .git at random moments, which the tests would see.
        git(self.repo, "config", "maintenance.auto", "false")
        git(self.repo, "config", "gc.auto", "0")
        (self.repo / "hook.json").write_text("original")
        (self.repo / "app.txt").write_text("broken")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.tree = self.base / "repo-t1"

    def swarm(self, *args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin or "")):
            code = swarm.main([args[0], "--cwd", str(self.repo), *args[1:]])
        return code, out.getvalue(), err.getvalue()

    def plan(self, *args):
        return self.swarm("solve", "it is broken", "--topic", "t1", *args)

    def state(self, topic="t1"):
        return json.loads((env.state_dir() / f"{topic}.json").read_text())

    def status(self, topic="t1"):
        return json.loads(self.swarm("status", topic, "--json")[1])["runs"][0]

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def board(self, topic="t1"):
        return comm.messages(env.board_root(self.repo) / topic)
