"""The blameless retro: what a team learned from a run that went wrong, kept only when the user says so.

It asks what about the way of working let something happen, never who did it. Lessons are plain text files beside the
saved team, not in the repository: a cloned project must not be able to bring instructions along.
"""

import hashlib
import re

import comm
import env

CAP = 20
LENGTH = 240
WHO = {"project": "everyone", "team": "the whole team", "lead": "the lead", "builder": "the builder",
       "reviewer": "the reviewer"}
_LINE_RE = re.compile(rf"\W*({'|'.join(WHO)})\W*:\W*(\w.*)", re.I)


def path(who, repo):
    """What is true for one project stays there; how agents work together goes with the team into every project."""
    folder = env.config_path().parent / "lessons"
    if who != "project":
        return folder / "team.md"
    main = env.main_checkout(repo)
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", main.name).strip("-") or "project"
    return folder / f"{name}-{hashlib.sha256(str(main).encode()).hexdigest()[:8]}.md"


def parse(text):
    """(who, lesson) from the first line that names who it is for, or None."""
    for line in text.splitlines():
        found = _LINE_RE.match(line.strip())
        if found:
            return found.group(1).lower(), comm._printable(found.group(2).strip().rstrip("*_ "), LENGTH)
    return None


def suggestion(lesson):
    """The whole lesson and how far it reaches, because that is what the user says yes to."""
    where = "this project" if lesson["who"] == "project" else "every project"
    why = f"{lesson['why']} " if lesson.get("why") else ""
    return f"{why}Blameless retro suggests, for {WHO[lesson['who']]}, in {where}: {lesson['text']}"


def read(where):
    try:
        lines = where.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    return [found for found in (parse(line) for line in lines if line.startswith("- ")) if found][:CAP]


def kept(repo):
    return read(path("project", repo)) + read(path("team", repo))


def keep(who, text, repo):
    """Add a lesson to its file and return the file. The same lesson is not added twice, and a full file is
    refused: every agent reads all of it on every turn."""
    where = path(who, repo)
    have = read(where)
    if (who, text) in have:
        return where
    if len(have) >= CAP:
        raise comm.CommError(f"There are {CAP} lessons already, and more would drown each other. Remove one in {where}")
    try:
        before = where.read_text(encoding="utf-8").rstrip("\n")
    except FileNotFoundError:
        whom = f"this project: {env.main_checkout(repo)}" if who == "project" else "the team"
        before = (f"# Lessons for {whom}\n\n"
                  "Agents read these on every turn. Edit or remove lines as you like; keep `- who: lesson`.\n")
    comm._atomic_write(where, f"{before}\n- {who}: {text}\n")
    return where


def for_turn(repo, role, job):
    """The lessons one agent needs now. With two agents the lead also reviews, and then reads as the reviewer."""
    mine = {"project", "team", role, *(("reviewer",) if job == "review" else ())}
    return "\n".join(f"- {text}" for who, text in kept(repo) if who in mine)


def trouble(state, rounds, sent_back):
    """What went wrong in this build, as facts from the record. Empty when there is nothing to look back at."""
    found = [sent_back] if sent_back else []
    for i, r in enumerate(rounds, 1):
        if r["review"] == "PASS" and r["check_exit"] in (0, None):
            continue
        test = {None: "no test command", 0: "tests passed"}.get(r["check_exit"], "tests failed")
        unmet = f", {r['unmet']} requirements not met" if r["unmet"] else ""
        found.append(f"Build {i} was not accepted: {test}, review said {r['review'] or 'nothing clear'}{unmet}.")
    if found:
        found += [f"{name} still objected to the plan when it was approved." for name in state["objections"]]
        if not state.get("opinions", {}).get("objected", 1):
            found.append("Nobody objected to the first proposal.")
    return found


TASK = (
    "The build is over. Hold a blameless retro: ask what about the way this team works let it happen, never which "
    "agent is at fault. What happened:\n{facts}\n"
    "If one lesson would have prevented it and will matter again in other work, answer with one line of under 200 "
    "characters, written as an instruction. Begin it with who it is for: `team:` (how you work together), `lead:`, "
    "`builder:`, `reviewer:`, or `project:` (a lasting fact about this project or what its user wants). Prefer how the "
    "team works over a detail of this change. If there is no such lesson, or you were already given it, answer NONE.")
