"""The team asks before it guesses, and learns from what went wrong, as far as the user agrees."""

import os
import unittest
from unittest import mock

from fakes import Sandbox, comm, retro


def fake(**switches):
    return mock.patch.dict(os.environ, {f"FAKE_{k.upper()}": v for k, v in switches.items()})


class AskFirstTest(Sandbox):
    def test_questions_stop_the_run_until_the_user_answers_once(self):
        with fake(ask="1"):
            code, out, _ = self.plan("--check", "true")
            self.assertEqual((code, self.state()["phase"]), (0, "asking"))
            self.assertIn("Keep the old name?", out)
            self.assertEqual(len(self.calls()), 1)
            run = self.status()
            self.assertEqual([a["id"] for a in run["actions"]], ["answer", "discard"])
            self.assertIn("Which file?", run["summary"])
            self.assertIn("answer t1", self.swarm("wait", "t1")[1])
            self.assertEqual(self.swarm("answer", "t1")[0], 1)
            code, out, _ = self.swarm("answer", "t1", "-", stdin="keep it, app.txt")
        self.assertEqual((code, self.state()["phase"]), (0, "planned"))
        again = [c["prompt"] for c in self.calls() if "propose a solution" in c["prompt"]][1]
        self.assertIn("keep it, app.txt", again)
        self.assertNotIn("make the first line QUESTIONS", again)
        self.assertEqual(self.swarm("answer", "t1", "x")[0], 1)
        self.assertIn("Asked you before planning: 1 run", self.swarm("stats")[1])

    def test_a_proposal_that_mentions_questions_is_a_proposal(self):
        from fakes import flow
        self.assertEqual(flow.questions("The fix is small.\nQUESTIONS\n- none"), [])
        self.assertEqual(flow.questions("QUESTIONS\nnothing listed"), [])
        self.assertEqual(flow.questions("**QUESTIONS**\n\n1. a?\n2) b?\n- c?\n- d?"), ["a?", "b?", "c?"])


class RetroTest(Sandbox):
    def build(self, lesson="reviewer: Do not reject what you cannot check.", review="CHANGES", topic="t1"):
        with fake(lesson=lesson, review=review):
            self.swarm("solve", "it is broken", "--topic", topic, "--check", "true")
            return self.swarm("approve", topic)[1]

    def retros(self):
        return [c for c in self.calls() if "Hold a blameless retro" in c["prompt"]]

    def test_no_retro_when_all_went_well(self):
        self.build(review="PASS")
        self.assertEqual(self.retros(), [])
        self.assertIn("No lessons yet", self.swarm("retro")[1])

    def test_a_lesson_reaches_the_agents_only_after_the_user_keeps_it(self):
        out = self.build()
        self.assertIn("suggests, for the reviewer: Do not reject", out)
        self.assertEqual(len(self.retros()), 1)
        self.assertIn("Build 3 was not accepted: tests passed, review said CHANGES", self.retros()[0]["prompt"])
        self.assertNotEqual(self.retros()[0]["cwd"], str(self.tree))
        learn = next(a for a in self.status()["actions"] if a["id"] == "learn")
        self.assertTrue(learn["user_only"])
        self.assertIn("Do not reject", learn["note"])
        self.assertNotIn("Do not reject", "".join(m["body"] for m in self.board()))
        self.assertIn("Suggested after t1", self.swarm("retro")[1])
        self.build(topic="t2", review="PASS")
        self.assertFalse(any("Do not reject" in c["prompt"] for c in self.calls()))

        self.assertIn("Kept for the reviewer", self.swarm("learn", "t1")[1])
        self.assertNotIn("learn", [a["id"] for a in self.status()["actions"]])
        before = len(self.calls())
        self.build(topic="t3", review="PASS")
        told = [c["prompt"] for c in self.calls()[before:] if "Do not reject" in c["prompt"]]
        self.assertTrue(told)
        self.assertTrue(any("Review the diff" in p for p in told))
        self.assertFalse(any("Carry out the final plan" in p for p in told))
        self.assertIn("without lessons, 1 of 1 with lessons", self.swarm("stats")[1])

    def test_team_lessons_travel_and_project_ones_stay(self):
        retro.keep("team", "Name the risk first.", self.repo)
        retro.keep("project", "Prices are in cents.", self.repo)
        other = self.base / "other"
        other.mkdir()
        self.assertEqual(retro.kept(other), [("team", "Name the risk first.")])
        self.assertEqual(len(retro.kept(self.repo)), 2)
        self.assertFalse(any("lesson" in p.name for p in self.repo.rglob("*")))

    def test_the_user_sending_work_back_is_worth_a_retro(self):
        self.build(review="PASS")
        with fake(lesson="project: Keep the old name."):
            self.swarm("change", "t1", "keep the name")
        self.assertIn("The user looked at the result and sent it back", self.retros()[0]["prompt"])
        self.swarm("apply", "t1")
        self.assertEqual([a["id"] for a in self.status()["actions"]], ["learn"])
        self.assertIn("Kept for the builder: Ask first", self.swarm("learn", "t1", "builder:", "Ask", "first")[1])

    def test_a_retro_that_fails_does_not_cost_the_result(self):
        real = retro.TASK
        with mock.patch.object(retro, "parse", side_effect=comm.CommError("no answer")):
            self.build()
        self.assertEqual(self.state()["phase"], "done")
        self.assertIn("never which agent", real)

    def test_the_list_is_short_and_the_users_edits_count(self):
        for i in range(retro.CAP):
            where = retro.keep("team", f"Lesson {i}", self.repo)
        retro.keep("team", "Lesson 1", self.repo)
        with self.assertRaises(comm.CommError):
            retro.keep("team", "One more", self.repo)
        where.write_text("# mine\n- lead: Read the tests.\nnot a lesson\n- nobody: x\n")
        self.assertEqual(retro.read(where), [("lead", "Read the tests.")])

    def test_only_a_line_that_names_who_it_is_for_counts(self):
        self.assertIsNone(retro.parse("NONE"))
        self.assertIsNone(retro.parse("We should all try harder."))
        self.assertEqual(retro.parse("- **team:** Ask early."), ("team", "Ask early."))


if __name__ == "__main__":
    unittest.main()
