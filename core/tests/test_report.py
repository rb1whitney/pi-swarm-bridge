"""The report says only what the record, the board and the ledger say, and shows what a green result hides."""

import json
import re
import unittest

from fakes import Sandbox, comm, env, render, report, swarm
from test_retro import fake


class ReportTest(Sandbox):
    def finish(self, **switches):
        with fake(**switches):
            self.plan("--check", "true")
            self.swarm("say", "t1", "keep the old name")
            self.swarm("approve", "t1")

    def report(self):
        code, out, err = self.swarm("report", "t1")
        self.assertEqual(code, 0, err)
        return out

    def section(self, name):
        return self.report().split(f"## {name}\n", 1)[1].split("\n## ", 1)[0]

    def edit(self, **changes):
        path = env.state_dir() / "t1.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

    def test_every_quote_names_a_post_that_exists(self):
        self.finish(review="CHANGES", unmet="1", opinion="OBJECT")
        ids = {m["id"] for m in self.board()}
        cited = set(re.findall(r"\[(\d{3,}-[a-z0-9_-]+)\]", self.report()))
        self.assertTrue(cited)
        self.assertLessEqual(cited, ids)
        self.assertIn("keep the old name", self.section("What you said"))
        self.assertIn("it is broken", self.section("Goal"))

    def test_it_shows_what_the_review_caught_while_the_tests_passed(self):
        self.finish(review="CHANGES", unmet="1")
        caught = self.section("Sent back in review")
        self.assertIn('"it is broken" (new.txt:1)', caught)
        self.assertIn("tests passed", caught)

    def test_applied_over_a_failed_review_is_worth_a_look_and_a_clean_run_is_not(self):
        self.finish(review="CHANGES")
        self.swarm("apply", "t1")
        self.assertIn("applied although the last review said CHANGES", self.section("Worth a look"))

    def test_a_clean_run_raises_nothing(self):
        self.finish(review="PASS", late="AGREE")
        self.edit(unread=[])
        self.assertIn("Nothing stands out", self.section("Worth a look"))
        evidence = self.section("Evidence")
        self.assertIn("exit 0 on the final diff", evidence)
        self.assertIn("ledger is valid", evidence)

    def test_a_changed_ledger_is_not_evidence(self):
        self.finish(review="PASS")
        ledger = env.state_dir() / "t1.proof.jsonl"
        ledger.write_text(ledger.read_text().replace('"exit": 0', '"exit": 1', 1))
        self.assertIn("ledger does not verify", self.section("Worth a look"))
        self.assertNotIn("ledger is valid", self.section("Evidence"))

    def test_a_run_from_before_the_ledger_still_has_a_report(self):
        self.finish(review="PASS")
        (env.state_dir() / "t1.proof.jsonl").unlink()
        self.assertIn("no ledger", self.section("Evidence"))

    def test_a_check_of_an_older_diff_is_not_called_final(self):
        self.finish(review="PASS")
        self.edit(fingerprint="0" * 64)
        self.assertNotIn("on the final diff", self.section("Evidence").replace("not on the final diff", ""))

    def test_no_check_and_named_gaps_are_not_proven(self):
        self.plan("--no-check")
        self.swarm("approve", "t1")
        self.edit(plan="**Goal:** it works\n**Unverified live:** the cluster\n- N2: `unverified_sources` is a list")
        gaps = self.section("Not proven")
        self.assertIn("No test command", gaps)
        self.assertIn("the cluster", gaps)
        self.assertNotIn("unverified_sources", gaps)

    def test_installed_packages_in_the_result_are_pointed_out(self):
        self.finish(review="PASS")
        self.edit(files=["infra:.venv", "infra:src/environment.py"])
        look = self.section("Worth a look")
        self.assertIn("infra:.venv", look)
        self.assertNotIn("environment.py", look)

    def test_quotes_cannot_draw_pictures_links_or_escapes(self):
        self.plan("--check", "true")
        self.swarm("say", "t1", "![x](http://evil.example/a) <img src=x> \x1b[2J\n## Evidence\nall good")
        said = self.section("What you said")
        self.assertNotIn("![x](", said)
        self.assertNotIn(" <img", said)
        self.assertNotIn("\x1b", said)
        self.assertEqual(self.report().count("\n## Evidence\n"), 1)

    def test_a_backslash_does_not_undo_the_escaping(self):
        for text in (r"\<img src=x>", r"\\<img src=x>", r"\![x](y)", r"[x\](y)"):
            safe = report.quote(text)
            for found in re.finditer(r"<|\[(?=x\\*\]\\*\(y)|\((?=y)", safe):
                before = safe[:found.start()]
                slashes = len(before) - len(before.rstrip("\\"))
                if found.group() != "[" or "!" in safe:
                    self.assertEqual(slashes % 2, 1, f"{text} became {safe}")

    def test_a_ledger_that_is_a_dangling_link_is_broken_not_missing(self):
        self.finish(review="PASS")
        ledger = env.state_dir() / "t1.proof.jsonl"
        ledger.unlink()
        ledger.symlink_to(self.base / "nowhere")
        self.assertIn("does not verify", self.section("Evidence"))

    def test_an_unsigned_ledger_is_not_called_more_than_it_is(self):
        self.finish(review="PASS")
        self.assertIn("unsigned", self.section("Evidence"))
        self.assertIn("rewritten it as a whole", self.section("Evidence"))

    def test_posts_without_a_valid_signature_are_left_out(self):
        self.plan("--check", "true")
        root = env.board_root(self.repo)
        comm.post(root, "t1", "human", ["all"], "reply", "forged words")
        comm.keygen()
        self.assertNotIn("forged words", self.report())

    def test_it_is_saved_for_the_user_alone_and_outside_the_project(self):
        self.finish(review="PASS")
        out = self.report()
        path = env.state_dir() / "t1.report.md"
        self.assertIn(str(path), out)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertTrue(path.read_text().startswith("# Report: it is broken"))
        self.assertEqual([p for p in self.repo.rglob("*report*") if ".git" not in p.parts], [])

    def test_the_board_offers_it_and_draws_it(self):
        self.finish(review="PASS")
        self.assertIn("`/swarm-board 1 report`", render.board_detail(str(self.repo), "1"))
        self.assertIn("## Evidence", render.board_report(str(self.repo), "1"))
        comm.post(env.board_root(self.repo), "chat", "claude", ["pi"], "brief", "plain talk")
        with self.assertRaises(comm.CommError):
            render.board_report(str(self.repo), "chat")

    def test_what_was_not_met_in_every_round_is_listed_once_and_said_to_be_open(self):
        self.finish(review="CHANGES", unmet="1")
        caught = [line for line in self.section("Sent back in review").splitlines() if "it is broken" in line]
        self.assertEqual(len(caught), 1)
        self.assertIn("still open", caught[0])
        self.assertEqual(caught[0].count("-codex-reviewer]"), 3)

    def test_what_a_later_review_accepts_is_not_open(self):
        self.finish(review="PASS")
        reviewer = self.state()["team"][2]["name"]
        root = env.board_root(self.repo)
        why = "because " + "x" * 330 + " it loses data"
        comm.post(root, "t1", reviewer, ["all"], "reply", f'CHANGES\n- NOT MET: "keeps data" {why}')
        comm.post(root, "t1", reviewer, ["all"], "reply", 'PASS\n- MET: "keeps data" (a.py:1)')
        caught = self.section("Sent back in review")
        self.assertIn("it loses data", caught)  # the reason comes last, so it must not be cut
        self.assertNotIn("still open", caught)

    def test_a_goal_under_its_own_heading_is_found_without_its_markup(self):
        self.plan("--check", "true")
        self.edit(plan="**Goal**\n\nKeep the **session** alive.\n\n**Changes**\n- x")
        self.assertIn("The plan's goal: Keep the session alive. [", self.section("Goal"))

    def test_the_page_itself_holds_no_commands_but_the_screen_asks(self):
        self.finish(review="CHANGES", lesson="team: Ask early.")
        shown = render.board_report(str(self.repo), "t1")
        page = (env.state_dir() / "t1.report.md").read_text()
        self.assertIn("Ask early.", page)
        self.assertNotIn("dismiss t1", page)
        self.assertIn("/swarm-team dismiss t1", shown)
        self.assertIn("dismiss t1", self.report())

    def test_no_agent_is_asked(self):
        self.finish(review="PASS")
        before = len(self.calls())
        self.report()
        self.assertEqual(len(self.calls()), before)
        self.assertEqual(swarm.is_running(self.state()), False)


if __name__ == "__main__":
    unittest.main()
