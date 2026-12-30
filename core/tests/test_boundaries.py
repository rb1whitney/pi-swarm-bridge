"""What must hold even when an agent, a file or a post does not behave."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from fakes import Sandbox, agents, comm, env, flow, render, swarm


def applied_event(run):
    lines = run.proof_path.read_text(encoding="utf-8").splitlines()
    return next(e for e in map(json.loads, lines) if e["phase"] == "apply")


class BoardTest(Sandbox):
    def call(self, *args, stdin=""):
        cmd = [sys.executable, "-B", render.__file__, "--cwd", str(self.repo)]
        return subprocess.run([*cmd, *args], input=stdin, capture_output=True, text=True, env=os.environ)

    def post(self):
        comm.post(env.board_root(self.repo), "notes", "agy", ["all"], "reply", "first")

    def last(self):
        return comm.messages(comm._topic_dir(env.board_root(self.repo), "notes"))[-1]

    def test_a_reply_from_the_board_is_in_the_users_name(self):
        """Agents are told that posts by this name are the user's own words; under any other name they are ignored."""
        self.post()
        self.assertEqual(self.call("board", "notes", "say", "please add a test").returncode, 0)
        self.assertEqual((self.last()["from"], self.last()["body"].strip()), (flow.USER, "please add a test"))

    def test_read_only_refuses_every_way_to_post(self):
        self.post()
        for args in (["board", "notes", "say", "x"], ["board", "notes", "reply", "x"], ["say", "notes", "x"]):
            r = self.call("--read-only", *args)
            self.assertEqual(r.returncode, 1, args)
            self.assertIn("only the user", r.stderr)
        self.assertEqual(self.last()["from"], "agy")
        self.assertEqual(self.call("--read-only", "board", "notes").returncode, 0)

    def test_a_read_only_view_does_not_offer_what_it_refuses(self):
        self.post()
        for target in ([], ["notes"]):
            self.assertIn("say <msg>", self.call("board", *target).stdout)
            shown = self.call("--read-only", "--swarm-cmd", "/x:swarm", "board", *target).stdout
            self.assertNotIn("say <msg>", shown)
            self.assertIn("Reply: `/x:swarm`", shown.replace("**", ""))
        running = {"actions": [{"id": "say", "enabled": True}]}
        self.assertIn("/b 1 say <msg>", render._action_hints(running, 1, "/b", "/x:swarm"))
        self.assertIn("Reply: `/x:swarm`", render._action_hints(running, 1, "/b", "/x:swarm", read_only=True))

    def test_a_reply_can_come_from_stdin(self):
        self.post()
        self.assertEqual(self.call("board", "notes", "say", "-", stdin="it's `$(x)`\n").returncode, 0)
        self.assertEqual(self.last()["body"].strip(), "it's `$(x)`")

    def test_nothing_hidden_is_drawn(self):
        text = "a\x9b31mb\x1b[31mc\u202ed\u2066e\u200bf\n\tg"
        for clean in (render._clean, flow.text_only):
            out = clean(text)
            self.assertFalse([c for c in out if c not in "\n\t" and (ord(c) < 32 or 126 < ord(c))], out)
            self.assertTrue(out.endswith("f\n\tg"))
            self.assertIn("delete it", clean("a\x1b]8;;delete it\x07b"), "what other agents can read, the user sees")


class ResultTest(Sandbox):
    def build(self):
        self.assertEqual(self.swarm("solve", "it is broken", "--topic", "t1", "--no-check")[0], 0)
        self.assertEqual(self.swarm("approve")[0], 0)
        return swarm.load("t1")

    def test_the_ledger_holds_the_hash_of_what_was_applied(self):
        run = self.build()
        reviewed = run.s["fingerprint"]
        (self.tree / "new.txt").write_text("edited by hand\n")
        applied = run.fingerprint(run.diff())
        self.assertEqual(self.swarm("apply", "--anyway")[0], 0)
        event = applied_event(run)
        self.assertNotEqual(applied, reviewed)
        self.assertEqual((event["diff_sha256"], event["reviewed_sha256"]), (applied, reviewed))

    def test_a_saved_patch_that_was_changed_is_not_what_gets_applied(self):
        run = self.build()
        patch = run.path.with_suffix(".patch")
        patch.write_text(patch.read_text().replace("build 1", "build X"))
        self.assertEqual(self.swarm("apply")[0], 0)
        self.assertEqual((self.repo / "new.txt").read_text(), "build 1\n")

    def test_binary_files_are_named_to_the_reviewer_and_the_user(self):
        run = self.build()
        self.assertEqual(run.s["unread"], ["data.bin"])
        self.assertRegex(run.summary(), "(?i)not shown to the reviewer.*data.bin")
        prompt = next(c["prompt"] for c in map(json.loads, self.log.read_text().splitlines())
                      if "Review the diff" in c["prompt"])
        self.assertRegex(prompt, "(?i)binary.*data.bin")
        self.assertIn("data.bin", self.swarm("report", "t1")[1].split("## Goal")[0])

    def test_a_link_out_of_the_repository_needs_a_second_look(self):
        run = self.build()
        (self.tree / "sub").mkdir()
        (self.tree / "inside").symlink_to("app.txt")
        (self.tree / "sub/up").symlink_to("../../elsewhere")
        (self.tree / "etc").symlink_to("/etc/hostname")
        run.save(fingerprint=run.fingerprint(run.diff()))
        code, _, err = self.swarm("apply")
        self.assertEqual(code, 1)
        self.assertRegex(err, "etc, sub/up")
        self.assertNotIn("inside", err)
        self.assertFalse((self.repo / "etc").is_symlink())
        self.assertIn("etc, sub/up", swarm.load("t1").summary())
        self.assertEqual(self.swarm("apply", "--anyway")[0], 0)
        self.assertTrue((self.repo / "etc").is_symlink())


class RulingTest(Sandbox):
    """The reviewer once passed a result without a word on half of what the user had asked for in a post."""
    post = "Approved. Skip unknown sources, but list them.\n- Always clean up the pods.\n\n```\n---\n```"

    def build(self, **fake):
        self.assertEqual(self.swarm("solve", "it is broken", "--topic", "t1", "--no-check")[0], 0)
        comm.post(env.board_root(self.repo), "t1", flow.USER, ["all"], "reply", self.post)
        with mock.patch.dict(os.environ, fake):
            self.assertEqual(self.swarm("approve")[0], 0)
        return swarm.load("t1")

    def test_every_part_of_a_post_is_put_to_the_reviewer(self):
        run = self.build()
        prompt = next(c["prompt"] for c in self.calls() if "Review the diff" in c["prompt"])
        ids = [p["id"] for p in run.user_parts()]
        self.assertEqual([p["text"] for p in run.user_parts()],
                         ["Approved.", "Skip unknown sources, but list them.", "Always clean up the pods."])
        for p in run.user_parts():
            self.assertIn(f"\n[{p['id']}] {p['text']}", prompt)
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(run.s["unruled"], [])
        self.assertNotIn("did not rule", run.summary() + self.swarm("report", "t1")[1])

    def test_a_part_without_a_ruling_is_named_to_the_user(self):
        self.assertEqual(self.swarm("solve", "x", "--topic", "t0", "--no-check")[0], 0)
        number = comm.messages(comm._topic_dir(env.board_root(self.repo), "t0"))[-1]["seq"] + 1
        self.swarm("discard", "t0")
        part = f"{number:03d}-human.3"
        run = self.build(FAKE_SKIP=part)
        self.assertEqual([p["id"] for p in run.s["unruled"]], [part])
        for text in (run.summary(), self.swarm("report", "t1")[1].split("## Goal")[0]):
            self.assertRegex(text, r"did not rule on.*Always clean up the pods\.")
            self.assertNotIn("Skip unknown", text)

    def test_only_a_ruling_counts_not_a_mention(self):
        parts = [{"id": f"004-human.{n}", "text": "x"} for n in range(1, 6)]
        review = ("PASS, see [004-human.1]\n- MET: [004-human.2] \"x\"\n- NOT MET: [004-human.3] no\n"
                  "- NOTHING ASKED: [004-human.4], [004-human.5]")
        self.assertEqual([p["id"] for p in flow.unruled(parts, review)], ["004-human.1"])
        self.assertEqual([r["met"] for r in flow.checklist(review)], [True, False])
        quoted = "- MET: [004-human.1] \"x, unlike [004-human.2]\" (a.py:1)\n- MET: `004-human.3` and 004-human.4 too"
        self.assertEqual([p["id"] for p in flow.unruled(parts, quoted)], ["004-human.2", "004-human.4", "004-human.5"])

    def test_a_long_paste_becomes_few_parts_and_loses_none(self):
        text = "\n".join(f"line {n}" for n in range(200))
        parts = flow.split_post(text)
        self.assertLessEqual(len(parts), flow.POST_PARTS)
        self.assertEqual(" ".join(parts).split(), text.split())


class BeforeApprovalTest(Sandbox):
    def test_no_python_from_the_project_folder_runs_while_looking_for_tests(self):
        ran, python = self.base / "ran", self.repo / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text(f"#!/bin/sh\necho x > '{ran}'\n")
        python.chmod(0o755)
        (self.repo / "tests").mkdir()
        (self.repo / "tests/test_a.py").write_text("")
        self.assertEqual(env.find_check(self.repo), ".venv/bin/python -m unittest discover -s tests")
        (self.repo / ".venv/lib/python3.12/site-packages/pytest").mkdir(parents=True)
        self.assertEqual(env.find_check(self.repo), ".venv/bin/python -m pytest -q")
        self.assertFalse(ran.exists())

    def test_the_lock_does_not_follow_a_link(self):
        target = self.base / "target"
        target.write_text("keep")
        swarm._path("t9").parent.mkdir(parents=True, exist_ok=True)
        swarm._path("t9").with_suffix(".lock").symlink_to(target)
        with self.assertRaises(OSError), swarm.working_on("t9"):
            pass
        self.assertEqual(target.read_text(), "keep")


class OmnigentBoundaryTest(unittest.TestCase):
    member = {"name": "claude-x", "kind": "claude", "model": None}

    def turn(self, *args, **more):
        backend = agents.OmnigentBackend("http://127.0.0.1:1", direct=mock.Mock())
        with mock.patch.object(agents, "run", return_value=(1, "", "stop")) as run:
            try:
                backend.turn(self.member, "x", ".", *args, **more)
            except comm.CommError:
                pass
        return backend.direct.turn, run

    def test_reading_turns_never_reach_a_session_that_can_write(self):
        direct, run = self.turn(False)
        self.assertEqual((direct.call_count, run.call_count), (1, 0))
        self.assertIs(direct.call_args.args[3], False)

    def test_a_building_session_may_edit_but_is_not_given_everything(self):
        cmd = self.turn(True)[1].call_args.args[0]
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "acceptEdits")

    def test_several_repositories_do_not_crash_it(self):
        direct, _ = self.turn(True, extra_dirs=("/b",))
        self.assertEqual(direct.call_args.kwargs["extra_dirs"], ("/b",))


if __name__ == "__main__":
    unittest.main()
