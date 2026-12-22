"""The terminal view next to an agent: what it draws, what each key does, and when it tells the user to look."""

import unittest

import swarm
import watch


def run(phase, running=False, topic="t1", **more):
    state = {"phase": phase, "plan_id": "004", **more.pop("state", {})}
    member = {"name": "claude-lead", "model": "haiku", "role": "lead", "state": "working" if running else "waiting"}
    found = {"topic": topic, "title": f"fix {topic}", "phase": phase, "label": more.pop("label", phase),
             "step": "lead writes", "seconds": 75, "is_running": running, "check": "make test", "plan": None,
             "objections": {}, "summary": None, "ready": None, "error": None, "team": [member],
             "actions": swarm.actions(state, running), "requirements": [], "brief": "it is broken"}
    found.update(more)
    return found


class Source:
    def __init__(self, *runs):
        self.runs, self.calls, self.notes = list(runs), [], []

    def status(self):
        return {"root": "/r", "start": swarm.START, "runs": self.runs}

    def posts(self, topic):
        return [{"id": "002-claude-lead", "ts": "2026-01-01T10:20:30", "from": "claude-lead", "to": ["all"],
                 "type": "proposal", "body": "change shop.py\x1b]52;c;Zm9v\x07"}]

    def diff(self, topic):
        return "diff --git a/shop.py b/shop.py\n-old\n+new\n"

    def act(self, id_, topic, text):
        self.calls.append((id_, topic, text))
        return True, "done"

    def notify(self, title, body):
        self.notes.append((title, body))


def view(*runs):
    source = Source(*runs)
    v = watch.View(source)
    v.refresh()
    return v, source


def text(v, width=100, height=30):
    return "\n".join(v.lines(width, height))


class WatchTest(unittest.TestCase):
    def test_empty_board_offers_a_safe_try(self):
        v, source = view()
        self.assertIn("t try it on a throwaway project", text(v))
        v.key("t")
        self.assertEqual(source.calls, [("demo", None, "")])

    def test_keys_are_the_runs_actions_and_nothing_else(self):
        v, source = view(run("planned", plan="**Goal:** keep the session", label="plan ready"))
        shown = text(v)
        self.assertIn("keep the session", shown)
        self.assertIn("b build it", shown)
        v.key("a")  # apply is not offered before the build
        self.assertEqual(source.calls, [])
        v.key("b")
        self.assertEqual(source.calls, [("approve", "t1", "")])

    def test_an_action_that_needs_words_asks_for_them_on_the_spot(self):
        v, source = view(run("planned", plan="p"))
        v.key("c")
        self.assertIn("What should be different?", text(v))
        for ch in "keep name":
            v.key(ch)
        v.key("KEY_BACKSPACE")
        v.key("e")
        v.key("\n")
        self.assertEqual(source.calls, [("change", "t1", "keep name")])
        v.key("c")
        v.key("\x1b")  # escape gives up without sending
        self.assertEqual(len(source.calls), 1)

    def test_what_is_not_possible_says_why(self):
        v, source = view(run("cancelled", state={"plan_id": None}))
        self.assertIn("there is no plan yet", text(v))
        v.key("b")
        self.assertEqual(source.calls, [])
        self.assertIn("Not now: there is no plan yet", text(v))

    def test_tab_walks_to_the_discussion_and_the_diff(self):
        v, _ = view(run("done", state={"review": "PASS", "check_exit": 0}, summary="READY: fixed"))
        v.key("\t")
        shown = text(v)
        self.assertIn("claude-lead", shown)
        self.assertNotIn("\x1b", shown)
        self.assertNotIn("\x07", shown)
        v.key("d")
        self.assertIn("+new", text(v))

    def test_a_shared_model_is_said_beside_the_plan(self):
        team = [{"kind": "claude", "model": "haiku"}, {"kind": "claude", "model": "haiku"}]
        v, _ = view(run("planned", plan="p", state={"team": team}))
        self.assertIn("both run Claude Haiku", text(v, width=200))

    def test_the_user_is_told_once_when_the_agents_are_done(self):
        working = run("discussing", running=True)
        v, source = view(working)
        self.assertEqual(source.notes, [])
        source.runs = [run("planned", plan="p", label="plan ready")]
        v.refresh()
        v.refresh()
        self.assertEqual(source.notes, [("Swarm: plan ready", "fix t1")])

    def test_what_an_action_said_is_shown_in_plain_words(self):
        v, source = view()
        source.act = lambda *a: (True, "topic=demo-1")
        v.key("t")
        self.assertIn("Started.", text(v))
        v, source = view(run("done", state={"review": "PASS", "check_exit": 0}))
        source.act = lambda *a: (True, "Applied to /r, not committed: shop.py\nUndo: git apply -R x.patch")
        v.key("a")
        self.assertIn("Applied to /r, not committed: shop.py Undo: git apply -R x.patch", text(v, 200))

    def test_another_run_that_finishes_does_not_take_the_screen(self):
        mine, other = run("planned", topic="t1", plan="p"), run("discussing", topic="t2", running=True)
        v, source = view(mine, other)
        source.runs = [run("planned", topic="t2", plan="q", label="plan ready"), mine]
        v.refresh()
        self.assertEqual(source.notes, [("Swarm: plan ready", "fix t2")])
        v.key("b")
        self.assertEqual(source.calls, [("approve", "t1", "")])

    def test_number_keys_pick_a_run(self):
        v, source = view(run("planned", topic="t1", plan="p"), run("planned", topic="t2", plan="q"))
        v.key("2")
        v.key("b")
        self.assertEqual(source.calls, [("approve", "t2", "")])

    def test_everything_fits_the_terminal(self):
        long = run("planned", plan="\n".join(f"- step {i} " + "word " * 40 for i in range(80)))
        for width, height in ((40, 12), (80, 24), (160, 50)):
            v, _ = view(long)
            lines = v.lines(width, height)
            self.assertLessEqual(len(lines), height)
            self.assertTrue(all(len(line) < width for line in lines), width)
            self.assertIn("b build it", "\n".join(lines))

    def test_a_long_plan_scrolls(self):
        v, _ = view(run("planned", plan="\n".join(f"line {i}" for i in range(100))))
        self.assertNotIn("line 90", text(v))
        for _ in range(10):
            v.key("KEY_NPAGE")
        self.assertIn("line 99", text(v))


class CardTest(unittest.TestCase):
    def test_a_card_names_the_state_and_the_keys(self):
        planned = run("planned", plan="p", label="plan ready")
        self.assertEqual(swarm.card(planned, "/swarm-bridge:watch"),
                         "**Swarm: plan ready**: fix t1\n\nIn the live view (/swarm-bridge:watch): "
                         "`b` build it, `c` change it, `x` drop it.")
        working = run("discussing", running=True, label="discussing")
        self.assertIn("Now: lead writes. Follow it live with /swarm-bridge:watch.",
                      swarm.card(working, "/swarm-bridge:watch"))


class CommandTest(unittest.TestCase):
    def test_without_a_terminal_it_says_how_to_open_one(self):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = swarm.main(["watch", "--cwd", "."])
        self.assertEqual(code, 1)
        self.assertIn("watch --window", err.getvalue())


class WindowTest(unittest.TestCase):
    def test_tmux_splits_and_terminals_get_their_own_flag(self):
        cmd = ["python3", "swarm.py", "watch"]
        split = watch.window_command(cmd, {"TMUX": "x"}, lambda n: n == "tmux")
        self.assertEqual(split[:3], ["tmux", "split-window", "-h"])
        self.assertEqual(watch.window_command(cmd, {}, lambda n: n == "foot"), ["foot", *cmd])
        self.assertEqual(watch.window_command(cmd, {}, lambda n: n == "kitty"), ["kitty", *cmd])
        self.assertEqual(watch.window_command(cmd, {}, lambda n: n == "gnome-terminal"), ["gnome-terminal", "--", *cmd])
        self.assertEqual(watch.window_command(cmd, {}, lambda n: n == "xterm"), ["xterm", "-e", *cmd])
        self.assertIsNone(watch.window_command(cmd, {}, lambda n: False))


class SourceTest(unittest.TestCase):
    def test_what_starts_in_the_view_is_led_by_the_agent_beside_it(self):
        source, ran = watch.Source("/r", "agy"), []
        source._run = lambda args, stdin="": ran.append(args) or (True, "", "")
        source.act("demo", None, "")
        source.act("solve", None, "x")
        source.act("approve", "t1", "")
        self.assertEqual(ran[0], ["demo", "--host", "agy", "--background", "--ask"])
        self.assertEqual(ran[1], ["solve", "--host", "agy", "--background", "--ask", "-"])
        self.assertNotIn("--host", ran[2])


if __name__ == "__main__":
    unittest.main()
