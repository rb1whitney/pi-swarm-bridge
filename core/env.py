"""What the workflow finds out about this machine: repository, board, installed agents, test command."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import comm

KINDS = ("claude", "pi", "agy", "codex")
# Only Claude gets a model by default, to keep a person's most expensive default out of a three-agent run.
DEFAULT_MODELS = {"claude": "sonnet"}
ROLES = ("lead", "builder", "reviewer", "advisor", "advisor2")
CONFIG = "~/.config/agent-comm/swarm.json"


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise comm.CommError(f"git {args[0]} failed: {comm._printable(r.stderr.strip())}")
    return r.stdout


def repo_top(cwd):
    try:
        return Path(git(cwd, "rev-parse", "--show-toplevel").strip())
    except (comm.CommError, OSError):
        return None


def board_root(cwd):
    """One board per repository: subfolders and linked worktrees share the main checkout's board."""
    named = os.environ.get("AGENT_COMM_ROOT")
    if named:
        path = Path(named).expanduser()
        return path if path.is_absolute() else Path(cwd) / path
    return main_checkout(cwd) / ".agent" / "comm"


def main_checkout(cwd):
    base = repo_top(cwd) or Path(cwd)
    try:
        common = Path(cwd, git(cwd, "rev-parse", "--git-common-dir").strip()).resolve()
        if common.name == ".git":
            base = common.parent
    except (comm.CommError, OSError):
        pass
    return base


def state_dir():
    base = Path(os.environ.get("AGENT_COMM_STATE", comm.DEFAULT_STATE_DIR)).expanduser()
    path = base / "swarm" / "solve"
    comm._mkdir(path)
    return path


# --- team ---------------------------------------------------------------------------------------

def config_path():
    return Path(os.environ.get("SWARM_CONFIG", CONFIG)).expanduser()


def saved_team():
    if os.environ.get("SWARM_TEAM"):
        return os.environ["SWARM_TEAM"]
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise comm.CommError(f"Cannot read {config_path()}: {exc}") from exc
    team = data.get("team") if isinstance(data, dict) else None
    return team if isinstance(team, str) and team.strip() else None


def save_team(text):
    path = config_path()
    if text is None:
        path.unlink(missing_ok=True)
    else:
        comm._atomic_write(path, json.dumps({"team": text}, indent=2) + "\n")


def installed():
    return [k for k in KINDS if shutil.which(k)]


def parse_team(text):
    """First agent leads, second builds, third reviews (with two, the lead reviews). Others only advise."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not 2 <= len(parts) <= len(ROLES):
        raise comm.CommError("A team is 2 to 5 agents, for example: claude,pi,agy")
    team = []
    for part, role in zip(parts, ROLES, strict=False):
        kind, _, model = part.partition(":")
        if kind not in KINDS:
            raise comm.CommError(f"Unknown agent '{comm._printable(kind)}'. Choose from {', '.join(KINDS)}.")
        model = model or DEFAULT_MODELS.get(kind)
        if model and (model.startswith("-") or any(c.isspace() for c in model)):
            raise comm.CommError(f"Invalid model '{comm._printable(model)}'")
        team.append({"name": f"{kind}-{role}", "kind": kind, "model": model, "role": role})
    return team


def auto_team(host=None, have=None):
    """The agent you are in leads and, if it must, reviews; somebody else builds. One agent a role, never more."""
    have = installed() if have is None else have
    if not have:
        raise comm.CommError(f"None of {', '.join(KINDS)} is on PATH, so there is nobody to ask.")
    order = [k for k in have if k == host] + [k for k in have if k != host]
    if len(order) == 1:
        order *= 3  # separate sessions, so the reviewer still has not seen the builder's reasoning
    elif len(order) == 2:
        order.append(order[0])
    return ",".join(order[:3])


def spec(team):
    return ",".join(m["kind"] + (f":{m['model']}" if m["model"] else "") for m in team)


ALONE = "one agent, no swarm"
ALONE_WHY = "best for a small bug with a clear request. Nobody is started and your request goes to one agent, as usual"


def pays_per_use(kind):
    """True when codex says it is logged in with an API key: every turn then costs money, not plan usage."""
    if kind != "codex" or not shutil.which(kind):
        return False
    try:
        r = subprocess.run([kind, "login", "status"], capture_output=True, text=True, timeout=10,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return "api key" in (r.stdout + r.stderr).lower()


def team_options(host=None):
    """[(team, who does what)], smallest first. Which is best changes with every model, so none is called that."""
    have = installed()
    if not have:
        return []
    me = host if host in have else have[0]
    others = [k for k in have if k != me]
    cost = {k: " (billed per use)" if pays_per_use(k) else "" for k in have}
    alone = "claude:sonnet,claude:sonnet,claude:opus" if me == "claude" else f"{me},{me},{me}"
    found = [(alone, f"{me} does everything{cost[me]}; " + ("another Claude model reviews" if me == "claude" else
                                                          "one model in every role, unless you name others"))]
    found += [(f"{me},{k}", f"{me} plans and reviews, {k} builds{cost[k]}") for k in others]
    found += [(f"{me},{me},{k}", f"{me} plans and builds, {k} reviews{cost[k]}") for k in others]
    if len(others) > 1:
        found.append((",".join([me, *others]), f"everyone{''.join(cost.values())}. The most opinions, and the longest "
                                               "wait"))
    return [(spec(parse_team(team)), why) for team, why in found]


def choose_team(text=None, host=None):
    return parse_team(text or saved_team() or auto_team(host))


def describe(team):
    return ", ".join(f"{m['name']}{' [' + m['model'] + ']' if m['model'] else ''}" for m in team)


def model_name(member):
    """The model behind a name, or None when only the agent's own settings know. pi and agy also run Claude models."""
    if not member["model"]:
        return None
    text = member["model"].lower().rsplit("/", 1)[-1]
    claude = re.search(r"opus|sonnet|haiku|fable|mythos", text)
    if claude:
        return f"Claude {claude.group().capitalize()}"
    return re.sub(r"-(minimal|low|medium|high|xhigh|max)$", "", text)


def same_model(team):
    """A warning when builder and reviewer share a model, whatever agent it runs in; None if not, or not known."""
    if len(team) < 2:
        return None
    builder, reviewer = team[1], team[2] if len(team) > 2 else team[0]
    name = model_name(builder)
    if name != model_name(reviewer) or (name is None and builder["kind"] != reviewer["kind"]):
        return None
    other = [k for k in installed() if k not in (builder["kind"], reviewer["kind"])
             and not (k == "claude" and (name or "").startswith("Claude"))]
    idea = f"{other[0]} could review instead" if other else "`capabilities` lists others"
    return f"builder and reviewer both run {name or builder['kind'] + ' with its default model'}, so they can miss " \
           f"the same things; {idea}"


# --- test command and dependencies ---------------------------------------------------------------

def find_check(top):
    """The project's own test command, or None. The plan shows it, so the user approves it too."""
    top = Path(top)
    try:
        scripts = json.loads((top / "package.json").read_text(encoding="utf-8")).get("scripts", {})
        test = scripts.get("test", "")
    except (OSError, ValueError, AttributeError):
        test = ""
    if test and "no test specified" not in test:
        for lock, tool in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lock", "bun run")):
            if (top / lock).exists():
                return f"{tool} test"
        return "npm test"
    if (top / "Cargo.toml").exists():
        return "cargo test"
    if (top / "go.mod").exists():
        return "go test ./..."
    if any((top / f).exists() for f in ("pyproject.toml", "setup.py", "pytest.ini", "tox.ini", "tests", "test")):
        # This runs before the user approves anything, so never start a python that came with the repository.
        python = next((f"{v}/bin/python" for v in (".venv", "venv")
                       if os.access(top / v / "bin/python", os.X_OK) and not git(top, "ls-files", "--", v).strip()),
                      "python3")
        has_pytest = subprocess.run([top / python if "/" in python else python, "-c", "import pytest"],
                                    capture_output=True, cwd="/").returncode == 0
        uses_pytest = any((top / f).exists() for f in ("pytest.ini", "conftest.py", "tests/conftest.py"))
        if has_pytest:
            return f"{python} -m pytest -q"
        if not uses_pytest and any(top.glob("test*/test_*.py")):
            return f"{python} -m unittest discover -s {next(top.glob('test*/test_*.py')).parent.name}"
        return None
    try:
        makefile = (top / "Makefile").read_text(encoding="utf-8", errors="replace")
    except OSError:
        makefile = ""
    return "make test" if any(line.startswith("test:") for line in makefile.splitlines()) else None


def link_dependencies(top, worktree):
    """A fresh worktree has no installed packages, so most test commands would fail before testing anything."""
    for name in ("node_modules", ".venv", "venv"):
        source, target = Path(top) / name, Path(worktree) / name
        if source.is_dir() and not target.exists() and not git(top, "ls-files", "--", name).strip():
            target.symlink_to(source, target_is_directory=True)


# --- doctor -------------------------------------------------------------------------------------

def _version(kind):
    try:
        r = subprocess.run([kind, "--version"], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
        return (r.stdout.strip() or r.stderr.strip()).splitlines()[0][:60]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "installed, but --version gave no answer"


def doctor(cwd, host=None, team=None):
    """List of {level: ok|warn|fail, name, text}. Reads only; nothing is created or changed."""
    out = []

    def add(level, name, text):
        out.append({"level": level, "name": name, "text": text})

    ok = sys.version_info >= (3, 11)
    add("ok" if ok else "fail", "python", f"{sys.version.split()[0]}{'' if ok else ', but 3.11 or newer is needed'}")
    have = installed()
    for kind in KINDS:
        if kind in have:
            add("ok", kind, _version(kind) + (", logged in with an API key: billed per use" if pays_per_use(kind)
                                              else ""))
        else:
            add("warn", kind, "not on PATH; the others do its part")
    if not have:
        add("fail", "agents", "install at least one of Claude Code, pi, Antigravity CLI or Codex CLI")
    top = repo_top(cwd)
    if top is None:
        add("fail", "repository", "this folder is not in a git repository; solve works in one (git init, then commit)")
    else:
        try:
            git(top, "rev-parse", "HEAD")
            dirty = bool(git(top, "status", "--porcelain").strip())
            add("ok", "repository", f"{top}{' (uncommitted changes are left out of a solve)' if dirty else ''}")
        except comm.CommError:
            add("fail", "repository", f"{top} has no commit yet; make one first")
        check = find_check(top)
        add("ok" if check else "warn", "tests",
            f"will run: {check}" if check else "no test command found; add one with --check \"your command\"")
    if have:
        try:
            chosen = choose_team(team, host)
            add("ok", "team", describe(chosen))
            if same_model(chosen):
                add("warn", "models", same_model(chosen))
        except comm.CommError as exc:
            add("fail", "team", str(exc))
    root = board_root(cwd)
    if comm._is_synced(root):
        add("warn", "board", f"{root} is in a synced folder; set AGENT_COMM_ROOT to a local one")
    else:
        add("ok", "board", str(root))
    try:
        key = comm.load_key()
        add("ok", "signing", "on" if key else "off; optional, for boards that others can write to (swarm.py sign)")
    except comm.CommError as exc:
        add("fail", "signing", str(exc))
    return out
