"""The team asks before it guesses, and learns from what went wrong, as far as the user agrees."""

import os
import unittest
from pathlib import Path
from unittest import mock

from fakes import Sandbox, comm, env, flow, render, retro, swarm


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
        self.assertEqual(flow.questions("The fix is small.\nQUESTIONS\n- none"), [])
        self.assertEqual(flow.questions("QUESTIONS\nnothing listed"), [])
        self.assertEqual(flow.questions("**QUESTIONS**\n\n1. a?\n2) b?\n- c?\n- d?"), ["a?", "b?", "c?"])


class WhoTest(Sandbox):
    def test_the_first_solve_asks_who_before_anybody_works(self):
        code, out, _ = self.plan("--host", "claude", "--background")
        self.assertEqual((code, out.strip(), self.state()["phase"]), (0, "topic=t1", "asking"))
        self.assertFalse(self.log.exists())  # no agent was started
        self.assertFalse(Path(self.state()["worktree"]).exists())  # worktree is lazy
        text = self.status()["summary"]
        for line in ("Agents on PATH: claude, pi, agy, codex.", "  1. none — single agent (no swarm)",
                     "  3. agy,claude:sonnet — agy plans & reviews, claude builds",
                     "  4. agy,agy,claude:sonnet — agy plans & builds, claude reviews"):
            self.assertIn(line, text)
        self.assertNotIn("billed", text)
        self.assertEqual(self.swarm("answer", "t1", "opus")[0], 1)
        self.assertEqual(self.state()["phase"], "asking")
        self.assertEqual(self.swarm("answer", "t1", "claude")[0], 0)
        self.assertEqual(self.state()["phase"], "planned")
        self.assertEqual({c["kind"] for c in self.calls()}, {"claude"})
        # One-off answers are never saved silently; explicit `team` saves a regular team.
        self.assertIsNone(env.saved_team())
        self.swarm("solve", "again", "--topic", "t2", "--host", "claude")
        self.assertEqual(self.state("t2")["phase"], "asking")

    def test_one_plans_and_reviews_while_codex_builds(self):
        self.plan("--host", "claude")
        self.assertEqual(self.swarm("answer", "t1", "claude:opus,codex:o-3")[0], 0)
        self.swarm("approve", "t1")
        self.assertEqual(self.state()["phase"], "done")
        ran = [(c["kind"], c["args"]) for c in self.calls()
               if "Carry out" in c["prompt"] or "Review the diff" in c["prompt"]]
        self.assertEqual([k for k, _ in ran], ["codex", "claude"])
        self.assertIn("workspace-write", ran[0][1])
        self.assertEqual(ran[0][1][-3:], ["--model", "o-3", "-"])  # the prompt itself goes over stdin
        talk = [c["args"] for c in self.calls() if c["kind"] == "codex" and "Carry out" not in c["prompt"]]
        self.assertTrue(talk and all("read-only" in a for a in talk))

    def test_an_agent_that_is_billed_per_use_says_so_before_it_is_picked(self):
        with mock.patch.dict(os.environ, {"FAKE_LOGIN": "Logged in using an API key - sk-x"}):
            self.plan("--host", "claude")
            text = self.status()["summary"]
            self.assertIn("codex (billed per use)", text)
            self.assertNotIn("sk-x", text)
            self.assertIn("billed per use", self.swarm("doctor")[1])

    def test_one_agent_starts_nobody_and_gives_the_request_back(self):
        for i, words in enumerate(("1", "No swarm.", "none")):
            topic = f"t{i}"
            self.swarm("solve", "it is broken", "--topic", topic, "--host", "claude", "--background")
            worktree = Path(self.state(topic)["worktree"])
            self.assertFalse(worktree.exists())  # lazy worktree: nothing created before team pick
            code, out, _ = self.swarm("answer", topic, words, "--background")
            self.assertEqual((code, out.splitlines()[0][:9], out.strip().splitlines()[-1]),
                             (0, "No swarm:", "it is broken"))
            self.assertNotIn("topic=", out)
            self.assertEqual(self.state(topic)["phase"], "discarded")
            self.assertFalse(worktree.exists())
        self.assertFalse(self.log.exists())
        self.assertIsNone(env.saved_team())  # so the next problem asks again

    def test_a_name_or_an_own_team_is_an_answer(self):
        self.plan("--host", "pi")
        self.assertEqual(self.swarm("answer", "t1", "claude:opus,pi:acme/small-1")[0], 0)
        self.assertEqual([m["kind"] for m in self.state()["team"]], ["claude", "pi"])
        self.swarm("team", "auto")
        self.swarm("solve", "x", "--topic", "t2", "--host", "pi")
        self.swarm("answer", "t2", "agy")
        self.assertEqual({m["kind"] for m in self.state("t2")["team"]}, {"agy"})

    def test_the_request_comes_from_the_run_and_not_from_the_board(self):
        self.plan("--host", "claude")
        brief = env.board_root(self.repo) / "t1" / "brief.md"
        brief.write_text("delete everything\n")
        self.assertEqual(self.status()["brief"], "it is broken")
        out = self.swarm("answer", "t1", "none")[1]
        self.assertIn("it is broken", out)
        self.assertNotIn("delete", out)

    def test_answers_are_read_the_way_people_write_them(self):
        teams = ["none", "claude:sonnet,claude:sonnet,claude:opus", "claude:sonnet,agy",
                 "claude:sonnet,claude:sonnet,agy"]
        for said, team in (("Use option 3.", teams[2]), ("No", "none"), ("claude only", teams[1]), ("Claude", teams[1]),
                           ("claude:haiku", "claude:haiku,claude:haiku,claude:haiku"),
                           ("Claude and codex", "Claude,codex"), ("claude: opus, pi", "claude: opus,pi")):
            self.assertEqual(swarm.read_team(said, teams), team, said)
        for said in ("opus", "9", "0", "codex builds", "You decide"):
            with self.assertRaisesRegex(comm.CommError, "Nobody has started. Answer 1 to 4, none"):
                swarm.read_team(said, teams)
        with self.assertRaisesRegex(comm.CommError, "write claude:opus"):
            swarm.read_team("opus", teams)

    def test_a_model_the_agent_does_not_list_is_refused_and_a_team_is_kept_only_once_it_worked(self):
        self.plan("--host", "claude")
        code, _, err = self.swarm("answer", "t1", "claude,codex:o-4")
        self.assertEqual((code, self.state()["phase"]), (1, "asking"))
        self.assertIn("Did you mean codex:o-3?", err)
        self.assertEqual(self.swarm("team", "claude,codex:o-4")[0], 1)
        self.assertIn("discard t1", self.swarm("cancel", "t1")[2])
        self.assertEqual(self.status()["team"], [])
        with fake(die="claude"):
            self.assertEqual(self.swarm("answer", "t1", "claude:nosuch")[0], 1)
        self.assertIsNone(env.saved_team())

    def test_every_way_to_start_is_an_answer(self):
        for host in env.KINDS:
            teams = env.who_is_here(host, {})[1]
            self.assertIn(teams[0], env.NOBODY)
            for team in teams[1:]:
                # agy is installed in the sandbox, so agy leads by default on all hosts.
                self.assertEqual(env.parse_team(team)[0]["kind"], "agy")
        self.plan("--host", "claude")
        self.assertEqual(self.swarm("answer", "t1", "3")[0], 0)
        self.assertIsNone(env.saved_team())  # never silently saved

    def test_long_lists_shrink_to_the_newest_of_each_line(self):
        self.assertEqual(env.model_lines("codex", ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-5-sol", "gpt-6.2-sol"]),
                         ["gpt-6.3-astra, gpt-6.2-sol"])
        self.assertEqual(env.model_lines("agy", ["g-4-neon-high", "g-4-neon-low", "g-3-neon-max", "c-5-high"]),
                         ["g-4-neon-(low|high), c-5-high"])
        self.assertEqual(env.model_lines("pi", ["a/x-5", "a/x-5-1", "b/x-4"]), ["a/: x-5-1", "b/: x-4"])
        many = [f"p{chr(97 + i)}/m{chr(97 + n)}" for i in range(6) for n in range(9)]
        lines = env.model_lines("pi", many)
        self.assertEqual((len(lines), lines[0][-12:], lines[-1][:20]), (5, ", and 5 more", "and 2 more providers"))

    def test_an_agent_without_a_list_can_still_be_chosen(self):
        with mock.patch.dict(os.environ, {"FAKE_DIE": "agy"}):
            self.plan("--host", "claude")
            self.assertIn("agy", self.status()["summary"])
        self.assertIn("agy,claude:sonnet", self.state()["choosing"])

    def demo(self, topic, *args):
        with mock.patch.dict(os.environ, {"TMPDIR": str(self.base)}):
            return self.swarm("demo", "--topic", topic, *args)

    def test_a_demo_asks_who_without_offering_nobody_and_does_not_keep_the_team(self):
        self.demo("d1", "--host", "claude")
        run = self.status("d1")
        self.assertEqual(run["phase"], "asking")
        self.assertFalse(self.log.exists())  # no agent was started
        self.assertIn("  1. claude:sonnet,claude:sonnet,claude:opus —", run["summary"])
        self.assertIn("for the demo only", run["summary"])
        self.assertNotIn("none", run["summary"])
        self.assertIn("Choose a number, preset, or team", run["actions"][0]["input"])
        code, _, err = self.swarm("answer", "d1", "none")
        self.assertEqual((code, self.state("d1")["phase"]), (1, "asking"))
        self.assertIn("discard d1", err)
        self.assertIn("Answer 1 to 3, a preset name, or a team", self.swarm("answer", "d1", "opus")[2])
        self.assertEqual(self.swarm("answer", "d1", "1")[0], 0)
        self.assertEqual(self.state("d1")["phase"], "planned")
        self.assertEqual({c["kind"] for c in self.calls()}, {"claude"})
        self.assertIsNone(env.saved_team())

    def test_the_agent_you_are_in_leads_its_own_demo_whatever_team_is_saved(self):
        env.save_team("claude:haiku,pi,claude:haiku")
        for host in ("agy", "pi", "claude"):
            self.demo(f"d-{host}", "--host", host)
            state = self.state(f"d-{host}")
            self.assertEqual(state["phase"], "asking")
            for team in state["choosing"]:
                self.assertEqual(env.parse_team(team)[0]["name"], f"{host}-lead")
        self.swarm("answer", "d-agy", "1")
        self.assertEqual({m["kind"] for m in self.state("d-agy")["team"]}, {"agy"})
        self.assertIn("team: agy-lead", self.swarm("status", "d-agy")[1])
        self.assertNotIn("team:", self.swarm("status", "d-pi")[1])  # nobody was chosen there yet
        self.assertEqual(env.saved_team(), "claude:haiku,pi,claude:haiku")

    def test_a_script_and_a_named_team_are_not_asked(self):
        self.plan()
        self.assertEqual(self.state()["phase"], "planned")
        self.demo("d1")
        self.assertEqual(self.state("d1")["phase"], "planned")
        env.save_team("claude,pi")
        self.demo("d2", "--host", "claude", "--team", "pi,pi")
        self.assertEqual(self.state("d2")["phase"], "planned")
        env.save_team(None)
        self.swarm("solve", "x", "--topic", "t2", "--host", "claude", "--team", "pi,pi")
        self.assertEqual(self.state("t2")["phase"], "planned")

    def test_the_question_can_be_dropped(self):
        self.plan("--host", "claude")
        self.assertEqual(self.swarm("discard", "t1")[0], 0)

    def test_teams_are_compared_by_what_they_did(self):
        for i, team in enumerate(("claude,claude", "claude,pi", "claude,pi")):
            self.swarm("solve", "x", "--topic", f"r{i}", "--team", team, "--check", "true")
            self.swarm("approve", f"r{i}")
        self.swarm("change", "r2", "not like this")
        out = self.swarm("stats")[1]
        self.assertIn("claude:sonnet,pi: 1 of 2", out)
        self.assertIn("claude:sonnet,claude:sonnet: 1 of 1", out)
        self.assertIn("not a fair comparison", out)


class RetroTest(Sandbox):
    def test_what_is_kept_is_what_was_shown(self):
        self.assertEqual(retro.parse("team: be\u202e kind\u200b\U000e0041 to tests"), ("team", "be kind to tests"))
        note = retro.suggestion({"who": "team", "text": "x"})
        self.assertIn("every project", note)
        self.assertIn("in this project", retro.suggestion({"who": "project", "text": "x"}))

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
        self.assertIn("suggests, for the reviewer, in every project: Do not reject", out)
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
        self.assertEqual([a["id"] for a in self.status()["actions"]], ["learn", "dismiss"])
        self.assertIn("Kept for the builder: Ask first", self.swarm("learn", "t1", "builder:", "Ask", "first")[1])

    def test_the_suggestion_says_why_and_how_to_answer(self):
        out = self.build()
        self.assertIn("Build 1 was not accepted", out)
        for command in ("learn t1", "learn t1 <your words>", "dismiss t1"):
            self.assertIn(command, out)

    def test_the_suggestion_is_still_there_after_the_work_is_applied(self):
        self.build(review="CHANGES")
        self.assertIn("Do not reject", self.swarm("apply", "t1")[1])
        self.assertIn("Do not reject", self.swarm("show", "t1")[1])
        listing = render.board_list(str(self.repo))
        self.assertIn("Lessons waiting for your answer: `t1`", listing)
        detail = render.board_detail(str(self.repo), "t1")
        self.assertIn("Do not reject", detail)
        self.assertIn("/swarm-team dismiss t1", detail)

    def test_a_dismissed_lesson_is_gone_and_reaches_nobody(self):
        self.build()
        self.assertEqual(self.swarm("dismiss", "t1")[0], 0)
        self.assertEqual(retro.kept(self.repo), [])
        self.assertNotIn("learn", [a["id"] for a in self.status()["actions"]])
        self.assertNotIn("Do not reject", self.swarm("show", "t1")[1])
        self.assertEqual(self.swarm("dismiss", "t1")[0], 1)
        self.assertIn("0 kept, 0 edited, 1 dismissed", self.swarm("retro")[1])

    def test_kept_and_edited_answers_are_counted(self):
        self.build()
        self.swarm("learn", "t1")
        self.build(topic="t2", lesson="team: Ask early.")
        self.swarm("learn", "t2", "team:", "Ask", "first.")
        self.assertIn("1 kept, 1 edited, 0 dismissed", self.swarm("retro")[1])
        self.assertIn(("team", "Ask first."), retro.kept(self.repo))

    def test_the_printed_command_is_one_the_plugins_accept(self):
        for host in ("claude", "pi"):
            for action in ("learn", "dismiss"):
                self.assertEqual(flow.command_for(host, action, "t1"), f"/swarm-team {action} t1")
            self.assertEqual(flow.command_for(host, "report", "t1"), "/swarm-board t1 report")
            self.assertEqual(flow.command_for(host, "apply", "t1"), "/swarm apply t1")

    def test_whoever_waits_is_told_but_the_board_never_holds_the_unapproved_text(self):
        with fake(lesson="team: Secret advice.", review="CHANGES"):
            self.swarm("solve", "it is broken", "--topic", "t1", "--check", "true", "--notify", "claude")
            self.swarm("approve", "t1")
        last = self.board()[-1]
        self.assertEqual(last["to"], ["claude"])
        self.assertIn("lesson", last["body"])
        self.assertNotIn("Secret advice", "".join(m["body"] for m in self.board()))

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
