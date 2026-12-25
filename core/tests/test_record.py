"""What is remembered about each agent, and what is said about two that share a model."""

import json
import os
import unittest
from unittest import mock

from fakes import Sandbox, env, record


class SameModelTest(Sandbox):
    def said(self, team):
        return env.same_model(env.parse_team(team))

    def test_one_model_behind_two_agents_is_noticed(self):
        self.assertIn("both run Claude Haiku", self.said("claude:opus,pi:claude-bridge/claude-haiku-5-5,claude:haiku"))
        self.assertIn("agy could review", self.said("claude:opus,pi:claude-bridge/claude-haiku-5-5,claude:haiku"))
        self.assertIn("gemini-4-neon", self.said("claude,pi:antigravity/gemini-4-neon,agy:gemini-4-neon-high"))
        self.assertIn("pi with its default model", self.said("claude,pi,pi"))

    def test_with_two_agents_the_lead_reviews(self):
        self.assertIn("Claude Haiku", self.said("claude:haiku,claude:haiku"))
        self.assertIsNone(self.said("claude:haiku,claude:opus"))

    def test_a_guess_is_not_a_warning(self):
        self.assertIsNone(self.said("claude,pi,agy"))
        self.assertIsNone(self.said("claude,pi,claude"))

    def test_it_is_said_where_a_team_is_chosen_and_before_building(self):
        team = "pi,claude:haiku,agy:claude-haiku-5-5-low"
        with mock.patch.dict(os.environ, {"SWARM_TEAM": team}):
            self.assertIn("both run Claude Haiku", self.swarm("team")[1])
        code, out, _ = self.swarm("doctor", "--team", team)
        self.assertEqual(code, 0)
        self.assertIn("both run Claude Haiku", out)
        self.assertIn("both run Claude Haiku", self.plan("--team", team)[1])
        run = self.status()
        self.assertIn("both run Claude Haiku", run["actions"][0]["note"])
        self.assertEqual(self.swarm("approve", "t1", "--background")[0], 0)  # it is a note, nothing is blocked
        self.swarm("wait", "t1")


class RecordTest(Sandbox):
    def stats(self, *args):
        return self.swarm("stats", *args)[1]

    def test_every_turn_and_review_is_noted(self):
        self.plan("--check", "true")
        self.swarm("approve", "t1")
        state = self.state()
        self.assertEqual([t["job"] for t in state["turns"]], ["talk"] * 4 + ["build", "review"])
        self.assertEqual({t["outcome"] for t in state["turns"]}, {"ok"})
        self.assertEqual(state["rounds"], [{"check_exit": 0, "review": "PASS", "unmet": 0}])
        self.swarm("apply", "t1")
        out = self.stats()
        self.assertIn("1 run, 1 built and reviewed", out)
        self.assertIn("Right on the first build: 1 of 1", out)
        self.assertIn("1 result, applied 1", out)
        self.assertIn("too few", out)

    def test_failures_and_rejections_count(self):
        with mock.patch.dict(os.environ, {"FAKE_DIE": "codex"}):
            self.plan("--check", "true")
        self.assertIn("failed", [t["outcome"] for t in self.state()["turns"] if t["kind"] == "codex"])
        with mock.patch.dict(os.environ, {"FAKE_REVIEW": "CHANGES"}):
            self.swarm("approve", "t1")
        self.assertIn("Reviews: 3, 3 sent back, 3 of those with passing tests", self.stats())

    def test_a_builder_that_edits_nothing_is_a_failure(self):
        self.plan("--check", "true")
        with mock.patch.dict(os.environ, {"FAKE_IDLE": "1"}):
            self.swarm("approve", "t1")
        self.assertEqual(self.state()["turns"][-1]["outcome"], "no_edit")

    def test_the_users_changes_count(self):
        self.plan("--check", "true")
        self.swarm("change", "t1", "smaller")
        self.swarm("approve", "t1")
        self.swarm("change", "t1", "again")
        self.assertEqual(self.state()["changes"], ["plan", "result"])
        self.assertIn("1 plan, changed 1, dropped 0", self.stats())
        self.swarm("discard", "t1")
        self.assertIn("applied 0, changed 1, dropped 1", self.stats())

    def test_demos_and_older_runs_are_left_out_and_said_so(self):
        self.assertIn("Nothing to count yet", self.stats())
        self.swarm("demo", "--topic", "d1")
        self.assertIn("1 demo run left out", self.stats())
        self.assertIn("1 run, 0 built", self.stats("--demos"))
        self.plan()
        path = env.state_dir() / "t1.json"
        path.write_text(json.dumps({k: v for k, v in self.state().items() if k != "turns"}))
        self.assertIn("1 run from before", self.stats())
        self.assertEqual(self.swarm("status")[0], 0)

    def test_json_has_the_turns_but_not_the_words(self):
        self.plan()
        text = self.stats("--json")
        self.assertEqual(len(json.loads(text)["runs"][0]["turns"]), 4)
        self.assertNotIn("it is broken", text)
        self.assertNotIn("PLAN body", text)
        self.assertNotIn(str(self.repo), text)
        self.assertNotIn('"t1"', text)

    def test_a_review_that_never_objects_is_questioned(self):
        runs = [{"turns": [], "team": [], "phase": "done", "rounds": [{"check_exit": 0, "review": "PASS"}]}] * 10
        self.assertIn("never sent anything back", record.report(runs)[1])


if __name__ == "__main__":
    unittest.main()
