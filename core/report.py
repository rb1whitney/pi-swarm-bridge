"""One page about one run, made only from its record, its board and its ledger.

No agent writes it or sums anything up: every line is either a fact this program looked up or a quote with the number
of the post it comes from. A quote can still be wrong; what the ledger backs is under Evidence and nowhere else.
"""

import re

import comm
import env
import flow
import proof
import retro

QUOTE = 320
MOST = 8
# Installed packages, caches and local secrets that a result should not carry.
STRAY = {".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".terraform", ".env"}
_GOAL_RE = re.compile(r"^\W*goal\b\W*(\w.*)", re.I | re.M)  # \W also crosses line ends, to below a heading
_NEED_RE = re.compile(r"^\s*[-*]\s*NOT MET\b[\s:-]*(.+)", re.M)
# Only a line that opens with such a label counts: the same words are often part of the work itself.
_GAP_RE = re.compile(r"^\W*((?:not (?:verified|proven|tested)|unverified|untested|unproven|known gaps?|gaps?)\b"
                     r"[^:`]{0,30}:\W*\S.*)", re.I)


def quote(text, limit=QUOTE):
    """Somebody else's words on one line, unable to start a heading, picture, link or tag of their own."""
    line = comm._printable(" ".join(flow.text_only(str(text)).replace("**", "").split()), 100_000)
    line = line if len(line) <= limit else line[:limit - 1].rstrip() + "…"
    # Backslashes first: one that is already there would otherwise undo the escape put after it.
    return line.replace("\\", "\\\\").replace("<", "\\<").replace("![", "!\\[").replace("](", "]\\(")


def bullets(lines, none):
    cut = [f"- … and {len(lines) - MOST} more on the board"] if len(lines) > MOST else []
    return [*(f"- {line}" for line in lines[:MOST]), *cut] or [none]


def after(text, words):
    """What follows the verdict an answer opens with."""
    return re.sub(rf"\A\W*(?:{'|'.join(words)})\b\W*", "", text.strip())


def read_ledger(run):
    """(events, what is wrong with it); None when the run has no ledger."""
    if not run.proof_path.exists() and not run.proof_path.is_symlink():
        return None, []
    raw = comm.board_key(run.root)
    ok, _, errors, events, _ = proof.verify_with_records(
        run.proof_path, key=proof.derive_key(raw, run.topic) if raw is not None else None,
        require_sig=bool(run.s.get("sign_proof")), allow_empty=False, topic=run.topic)
    return events, [] if ok else errors or ["unknown error"]


def evidence(run, events, broken):
    """Table rows from the ledger. A ledger that does not verify proves nothing, so then none of it is shown."""
    s = run.s
    if events is None:
        code = s.get("check_exit")
        said = "no test result" if code is None else f"tests ended with exit {code}"
        return [f"This run has no ledger. Its own record says: {said}, last review {s.get('review') or 'none'}."]
    if broken:
        return ["The ledger does not verify, so nothing in it is used here."]
    out = ["The ledger is valid and signed with this machine's board key." if run.s.get("sign_proof") else
           "The ledger is valid but unsigned: no entry was edited or moved by itself, though somebody with access to "
           "this account could have rewritten it as a whole."]
    last = max((i for i, e in enumerate(events) if e["phase"] == "diff"), default=len(events))
    for e in events[last:]:
        if e["phase"] == "check":
            same = e.get("diff_sha256") and e.get("diff_sha256") == s.get("fingerprint")
            where = "on the final diff" if same else "not on the final diff"
            out.append(f"{quote(e.get('repo') or 'tests', 80)}: {quote(e.get('cmd') or '', 160)} ended with exit "
                       f"{e.get('exit')} {where} [ledger {e['seq']}]")
        elif e["phase"] == "review":
            needs = e.get("requirements") or []
            out.append(f"Review: {quote(e.get('verdict') or 'unclear', 20)}, {sum(bool(r['met']) for r in needs)} of "
                       f"{len(needs)} requirements met, by {e['actor']} [ledger {e['seq']}]")
    return out


def worth_a_look(run, events, broken):
    """What a green result can hide, as facts from the record: failed or missing tests, an open review, stray
    files."""
    s, out = run.s, []
    built = s["phase"] in ("done", "applied")
    if broken:
        out.append(f"The ledger does not verify: {quote(broken[0], 160)}")
    if s["phase"] in ("failed", "cancelled") and s.get("error"):
        out.append(f"It stopped: {quote(s['error'])}")
    if built and s.get("review") != "PASS":
        said = s.get("review") or "nothing clear"
        out.append(f"It was applied although the last review said {said}." if s["phase"] == "applied"
                   else f"The last review said {said}.")
    if built and s.get("check_exit") not in (0, None):
        out.append(f"The tests failed with exit {s['check_exit']}.")
    if s.get("check_before") not in (0, None):
        out.append("The tests already failed before the change.")
    if any(e["phase"] == "apply" and e.get("anyway") for e in events or []) and not broken:
        out.append("It was applied with --anyway, which lets changes made after the review through.")
    if s.get("outside_scope"):
        out.append(f"Files were changed outside the agreed scope: {quote(', '.join(s['outside_scope']))}")
    if s.get("unruled"):
        out.append(f"The reviewer did not rule on {len(s['unruled'])} of the things you posted: "
                   + quote("; ".join(f"{p['text']} [{p['id']}]" for p in s["unruled"]), 700))
    if s.get("unread"):
        out.append("Binary files changed, and the reviewer was not shown their contents: "
                   + quote(", ".join(s["unread"])))
    stray = [f for f in s.get("files") or [] if STRAY & set(re.split(r"[:/]", f))]
    if stray:
        out.append(f"The result carries files that are usually not kept: {quote(', '.join(stray))}")
    if s.get("dirty_base") and built:
        out.append("Your checkout had uncommitted changes when it started; the agents did not see them.")
    out += [f"{name} still objected when the plan was finished." for name in s.get("objections") or {}]
    return out


def goal(run):
    plan, out = run.s.get("plan") or "", []
    out.append(f"You asked: {quote(run.brief())}")
    found = _GOAL_RE.search(plan)
    if found:
        out.append(f"The plan's goal: {quote(found.group(1))} [{run.s['plan_id']}]")
    elif plan:
        out.append(f"The plan names no goal. It begins: {quote(plan)} [{run.s['plan_id']}]")
    else:
        out.append("There is no plan yet.")
    return out


def disputed(run, posts):
    out, names = [], {m["name"] for m in run.team}
    for i, m in enumerate(posts):
        if m["from"] in names and flow.verdict(m["body"], ("AGREE", "OBJECT")) == "OBJECT":
            agreed = next((p["id"] for p in posts[i + 1:] if p["from"] == m["from"]
                           and flow.verdict(p["body"], ("AGREE", "OBJECT")) == "AGREE"), None)
            then = f" Agreed later [{agreed}]." if agreed else ""
            out.append(f"{m['from']}: {quote(after(m['body'], ('OBJECT',)))} [{m['id']}]{then}")
    return out


def sent_back(run, posts):
    """What the reviews found unmet. The same finding in several rounds is one line that says so."""
    out, reviewer = [], run.reviewer["name"] if run.reviewer else None
    reviews = [m for m in posts if m["from"] == reviewer and flow.verdict(m["body"], ("PASS", "CHANGES"))]
    needs = {}  # a requirement that several reviews found unmet, by its words -> (newest reason, posts)
    for m in reviews:
        unmet = _NEED_RE.findall(m["body"])
        for text in unmet:
            named = re.match(r'(?:\[[\w.-]+\]\s*)?"(.+?)"(?=\s|$)', text)
            _, seen = needs.pop(named.group(1) if named else text, ("", []))
            needs[named.group(1) if named else text] = (text, [*seen, m["id"]])
        if not unmet and flow.verdict(m["body"], ("PASS", "CHANGES")) == "CHANGES":
            out.append(f"{quote(after(m['body'], ('CHANGES',)))} [{m['id']}]")
    for text, ids in needs.values():
        still = ", still open in the last review" if ids[-1] == reviews[-1]["id"] else ""
        out.append(f"Not met{still}: {quote(text, 700)} {' '.join(f'[{i}]' for i in ids)}")
    missed = sum(r.get("check_exit") == 0 and r.get("review") != "PASS" for r in run.s.get("rounds") or [])
    if out and missed:
        out.insert(0, f"The tests passed on {builds(missed)} that the review did not accept, so the tests do not "
                      "cover what is below.")
    return out


def builds(n):
    return "1 build" if n == 1 else f"{n} builds"


def unproven(run, posts):
    s, out = run.s, []
    if not s.get("check") and not any(r.get("check") for r in run.repos):
        out.append("No test command was given, so nothing was tested.")
    built = [m for m in posts if m["type"] == "done" and run.builder and m["from"] == run.builder["name"]][-1:]
    for text, source in [(s.get("plan") or "", s.get("plan_id")), *((m["body"], m["id"]) for m in built)]:
        out += [f"{quote(m.group(1))} [{source}]" for m in map(_GAP_RE.match, text.splitlines()) if m]
    return out


def lesson(run):
    if run.s.get("lesson"):
        return [f"{quote(retro.suggestion(run.s['lesson']), 700)} Not answered yet."]
    answer = run.s.get("lesson_answer")
    if answer:
        return [f"You {answer['answer']} this one, for {retro.WHO[answer['who']]}: {quote(answer['text'])}"]
    return ["None was suggested."]


def render(run, label):
    """The whole page. Section order is by what the reader should see first, not by when it happened."""
    key = comm.board_key(run.root)
    tdir = comm._topic_dir(run.root, run.topic)
    posts = [m for m in comm.messages(tdir) if comm.trusted(key, m)] if tdir.is_dir() else []
    events, broken = read_ledger(run)
    said = [f"{quote(m['body'])} [{m['id']}]" for m in posts if m["from"] == flow.USER and m["type"] != "brief"]
    repos = ", ".join(quote(r["name"], 80) for r in run.repos)
    sections = [
        ("Worth a look", bullets(worth_a_look(run, events, broken),
                                 "Nothing stands out in the record. That does not say the goal was the right one.")),
        ("Goal", bullets(goal(run), "")),
        ("What you said", bullets(said, "Nothing after the request.")),
        ("Disputed before the build", bullets(disputed(run, posts), "Nobody objected.")),
        ("Sent back in review", bullets(sent_back(run, posts), "Nothing.")),
        ("Evidence", bullets(evidence(run, events, broken), "")),
        ("Not proven", bullets(unproven(run, posts),
                               "Neither the plan nor the builder named a gap. That does not mean there is none.")),
        ("Lesson", lesson(run)),
    ]
    head = [f"# Report: {quote(run.s['title'], 120)}", "",
            f"`{run.topic}`, {label}, in {repos}. Team: {env.describe(run.team)}.", "",
            "Quotes are shortened, and the brackets name the post they come from. They are what somebody said, not "
            "proof. "
            "They can hold private details, so read this before you share it."]
    return "\n".join([*head, *(line for name, lines in sections for line in ("", f"## {name}", "", *lines))]) + "\n"
