"""Tests for hardened core/proof.py hash-chained proof ledger and optional signing."""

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agents  # noqa: E402
import comm  # noqa: E402
import env  # noqa: E402
import proof  # noqa: E402
import swarm  # noqa: E402


def _git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {r.stderr}")
    return r.stdout


class _FakeBackend:
    def check(self, team):
        return None

    def turn(self, member, prompt, cwd, write, seconds=None, extra_dirs=()):
        if write:
            (Path(cwd) / "app.txt").write_text("updated\n", encoding="utf-8")
            return "Updated app.txt"
        if member["role"] == "reviewer":
            return "PASS\nRequirements:\n- MET: \"update app\" (app.txt:1)"
        return "AGREE"


class ProofLedgerUnitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="proof-unit-")
        self.base = Path(self._tmp.name)
        self.ledger = self.base / "topic.proof.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def test_unsigned_chain_mode_0600_and_explain(self):
        r0 = proof.append(self.ledger, {"phase": "plan", "actor": "agy-lead", "detail": "plan_id=001"}, topic="t1")
        r1 = proof.append(
            self.ledger,
            {"phase": "check", "actor": "swarm", "repo": "app", "exit": 0, "cmd": "pytest"},
            topic="t1",
        )
        self.assertEqual(r0["prev_hash"], proof.GENESIS)
        self.assertEqual(r1["prev_hash"], r0["hash"])
        self.assertNotIn("sig", r0)
        mode = stat.S_IMODE(self.ledger.stat().st_mode)
        self.assertEqual(mode, 0o600)
        ok, root, errors = proof.verify(self.ledger, topic="t1", allow_empty=False)
        self.assertTrue(ok)
        self.assertEqual(root, r1["hash"])
        self.assertEqual(errors, [])
        rendered = proof.explain(self.ledger, topic="t1", allow_empty=False)
        self.assertIn("Proof Ledger: VALID (unsigned, 2 events)", rendered)
        self.assertIn(f"Root: {root}", rendered)
        self.assertIn("exit 0", rendered)

    def test_tamper_delete_reorder_and_tail_truncation(self):
        r0 = proof.append(self.ledger, {"phase": "plan", "actor": "lead"}, topic="t1")
        proof.append(self.ledger, {"phase": "check", "actor": "swarm", "exit": 1}, topic="t1")
        r2 = proof.append(self.ledger, {"phase": "done", "actor": "swarm", "outcome": "READY"}, topic="t1")
        lines = self.ledger.read_text(encoding="utf-8").splitlines()

        # Tamper middle record -> root must be None
        mid = json.loads(lines[1])
        mid["exit"] = 0
        self.ledger.write_text(
            "\n".join([lines[0], json.dumps(mid, sort_keys=True), lines[2]]) + "\n", encoding="utf-8",
        )
        ok, root, errors = proof.verify(self.ledger, topic="t1")
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertTrue(any("hash mismatch" in e for e in errors))

        # Delete middle record
        self.ledger.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
        ok, root, errors = proof.verify(self.ledger, topic="t1")
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertTrue(any("expected int seq=1" in e or "broken prev_hash" in e for e in errors))

        # Reorder records
        self.ledger.write_text("\n".join([lines[1], lines[0], lines[2]]) + "\n", encoding="utf-8")
        ok, root, errors = proof.verify(self.ledger, topic="t1")
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertTrue(errors)

        # Tail truncation caught by expect_root
        self.ledger.write_text(lines[0] + "\n", encoding="utf-8")
        ok, root, errors = proof.verify(self.ledger, topic="t1", expect_root=r2["hash"])
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertTrue(any("root mismatch" in e for e in errors))
        ok_ok, root_ok, _ = proof.verify(self.ledger, topic="t1", expect_root=r0["hash"])
        self.assertTrue(ok_ok)
        self.assertEqual(root_ok, r0["hash"])

    def test_empty_file_rejected_when_signed_or_disallowed(self):
        self.ledger.write_bytes(b"")
        key = proof.derive_key(b"board-key", "t1")
        ok_sig, root_sig, _ = proof.verify(self.ledger, key=key, require_sig=True)
        self.assertFalse(ok_sig)
        self.assertIsNone(root_sig)
        ok_dis, root_dis, _ = proof.verify(self.ledger, allow_empty=False)
        self.assertFalse(ok_dis)
        self.assertIsNone(root_dis)

    def test_signing_domain_separation_and_mixed_rejection(self):
        with self.assertRaises(ValueError):
            proof.append(self.ledger, {"phase": "plan", "actor": "lead"}, key=None, require_sig=True, topic="t1")

        board_key = b"test-board-key-bytes"
        k_t1 = proof.derive_key(board_key, "t1")
        k_t2 = proof.derive_key(board_key, "t2")
        proof.append(self.ledger, {"phase": "plan", "actor": "lead"}, key=k_t1, require_sig=True, topic="t1")
        ok, root, errors = proof.verify(self.ledger, key=k_t1, require_sig=True, topic="t1")
        self.assertTrue(ok)
        self.assertIsNotNone(root)
        self.assertEqual(errors, [])

        # Cross-topic replay rejected
        ok_cross, root_cross, _ = proof.verify(self.ledger, key=k_t2, require_sig=True, topic="t2")
        self.assertFalse(ok_cross)
        self.assertIsNone(root_cross)

        # Unsigned append to signed ledger refused
        with self.assertRaises(ValueError):
            proof.append(self.ledger, {"phase": "done", "actor": "swarm"}, key=None, topic="t1")

        # Mixed signed + unsigned on disk rejected
        raw = self.ledger.read_text(encoding="utf-8")
        second = {"seq": 1, "ts": "2026-12-26T00:00:00Z", "phase": "done", "actor": "swarm",
                  "prev_hash": root, "mode": "unsigned", "topic": "t1"}
        second["hash"] = proof.hash_bytes(proof._canonical(second))
        self.ledger.write_text(raw + json.dumps(second, sort_keys=True) + "\n", encoding="utf-8")
        ok_mix, root_mix, errs_mix = proof.verify(self.ledger, key=k_t1, require_sig=False, topic="t1")
        self.assertFalse(ok_mix)
        self.assertIsNone(root_mix)
        self.assertTrue(any("mixed" in e or "missing required signature" in e for e in errs_mix))

    def test_null_sig_non_ascii_sig_bool_seq_and_reserved_keys(self):
        with self.assertRaises(ValueError):
            proof.append(self.ledger, {"phase": "plan", "actor": "lead", "seq": 99}, topic="t1")
        with self.assertRaises(ValueError):
            proof.append(self.ledger, {"phase": "plan", "actor": "lead", "ts": "fake"}, topic="t1")
        with self.assertRaises(ValueError):
            proof.append(self.ledger, {"phase": "plan", "actor": "lead", "x": float("nan")}, topic="t1")

        # Non-ASCII sig must NOT raise TypeError
        rec = {"seq": 0, "ts": "2026-12-26T00:00:00Z", "phase": "plan", "actor": "lead",
               "prev_hash": proof.GENESIS, "mode": "unsigned", "topic": "t1"}
        rec["hash"] = proof.hash_bytes(proof._canonical(rec))
        rec["sig"] = "hmac-sha256:\u00e9"
        self.ledger.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        ok, root, errs = proof.verify(self.ledger, key=b"k", topic="t1")
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertTrue(any("invalid signature format" in e for e in errs))

        # Null sig rejected
        rec["sig"] = None
        self.ledger.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        ok, _, errs = proof.verify(self.ledger, key=b"k", topic="t1")
        self.assertFalse(ok)
        self.assertTrue(any("invalid signature format" in e for e in errs))

        # Boolean seq rejected
        rec.pop("sig")
        rec["seq"] = False
        rec["hash"] = proof.hash_bytes(proof._canonical({k: v for k, v in rec.items() if k != "hash"}))
        self.ledger.write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
        ok, _, errs = proof.verify(self.ledger, topic="t1")
        self.assertFalse(ok)
        self.assertTrue(any("expected int seq=0" in e for e in errs))

    def test_utf8_u2028_duplicate_keys_symlink_and_injection(self):
        # U+2028 inside JSON stays valid because we split strictly on '\n'
        proof.append(self.ledger, {"phase": "plan", "actor": "lead", "detail": "a\u2028b"}, topic="t1")
        ok, _, errs = proof.verify(self.ledger, topic="t1")
        self.assertTrue(ok, errs)

        # Injection neutralized in explain()
        proof.append(
            self.ledger,
            {"phase": "check", "actor": "\x1b]0;pwn\x07\u202e|x|\n|fake|`code`", "detail": "ok"},
            topic="t1",
        )
        rendered = proof.explain(self.ledger, topic="t1")
        self.assertNotIn("\x1b", rendered)
        self.assertNotIn("\u202e", rendered)
        self.assertNotIn("\n|fake|", rendered)

        # Duplicate JSON key rejected
        dup_path = self.base / "dup.proof.jsonl"
        dup_path.write_text('{"seq":0,"seq":1,"ts":"t","phase":"p","actor":"a","prev_hash":"'
                            + proof.GENESIS + '"}\n', encoding="utf-8")
        ok_dup, _, errs_dup = proof.verify(dup_path)
        self.assertFalse(ok_dup)
        self.assertTrue(any("duplicate" in e for e in errs_dup))

        # Invalid UTF-8 handled without crashing
        bad_utf8 = self.base / "bad.proof.jsonl"
        bad_utf8.write_bytes(b"\xff\xfe\n")
        ok_u, _, errs_u = proof.verify(bad_utf8)
        self.assertFalse(ok_u)
        self.assertTrue(any("UTF-8" in e for e in errs_u))

        # Symlink rejected for append, verify, and file_sha256
        target = self.base / "real.txt"
        target.write_text("hi\n", encoding="utf-8")
        link = self.base / "link.proof.jsonl"
        link.symlink_to(target)
        self.assertIsNone(proof.file_sha256(link))
        ok_s, _, _ = proof.verify(link)
        self.assertFalse(ok_s)
        with self.assertRaises((OSError, ValueError)):
            proof.append(link, {"phase": "plan", "actor": "lead"})

        # Missing trailing newline blocks append
        partial = self.base / "partial.proof.jsonl"
        rec = proof.append(partial, {"phase": "plan", "actor": "lead"})
        partial.write_text(json.dumps(rec, sort_keys=True), encoding="utf-8")
        with self.assertRaises(ValueError):
            proof.append(partial, {"phase": "done", "actor": "swarm"})


class ProofLedgerIntegrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="proof-int-")
        self.base = Path(self._tmp.name)
        self.repo = self.base / "demo-repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.name", "Test")
        _git(self.repo, "config", "user.email", "test@example.com")
        (self.repo / "app.txt").write_text("orig\n", encoding="utf-8")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-q", "-m", "init")
        self.home = self.base / "home"
        self.home.mkdir()
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._tmp.cleanup()

    def test_flow_records_signed_chain_with_causal_check_binding(self):
        args = swarm.parser().parse_args([
            "solve", "--cwd", str(self.repo), "--team", "agy,claude,agy",
            "--topic", "proof-signed", "--check", "python3 -c 'import sys; sys.exit(0)'",
            "--sign-proof", "--background", "update app",
        ])
        with mock.patch.object(comm, "board_key", return_value=b"integration-board-key"):
            with mock.patch.object(agents, "backend", return_value=_FakeBackend()):
                run = swarm.start("update app", self.repo, env.board_root(args.cwd), args)
            run.build()
            out_json = io.StringIO()
            with contextlib.redirect_stdout(out_json):
                rc = swarm.cmd_proof(swarm.parser().parse_args([
                    "proof", "--cwd", str(self.repo), "--json", "--require-sig", "proof-signed",
                ]))
            self.assertEqual(rc, 0)
            data = json.loads(out_json.getvalue())
            self.assertTrue(data["ok"])
            self.assertTrue(data["signed"])
            phases = [e["phase"] for e in data["events"]]
            self.assertIn("start", phases)
            self.assertIn("diff", phases)
            self.assertIn("check", phases)
            self.assertIn("review", phases)
            self.assertIn("done", phases)
            # Causal binding: attempt check carries diff_sha256 matching diff event + log_sha256
            attempt_checks = [e for e in data["events"] if e["phase"] == "check" and e.get("stage") == "attempt"]
            diff_events = [e for e in data["events"] if e["phase"] == "diff"]
            self.assertTrue(attempt_checks)
            self.assertEqual(attempt_checks[0]["diff_sha256"], diff_events[0]["diff_sha256"])
            self.assertEqual(len(attempt_checks[0]["log_sha256"]), 64)

            # Tampered ledger returns exit 1 on --verify-only
            run.proof_path.write_text(run.proof_path.read_text(encoding="utf-8") + "corrupt\n", encoding="utf-8")
            out_bad = io.StringIO()
            with contextlib.redirect_stdout(out_bad):
                rc_bad = swarm.cmd_proof(swarm.parser().parse_args([
                    "proof", "--cwd", str(self.repo), "--verify-only", "proof-signed",
                ]))
            self.assertEqual(rc_bad, 1)
            self.assertIn("INVALID", out_bad.getvalue())
        swarm.cleanup(run)

    def test_sign_proof_fails_loudly_without_board_key(self):
        args = swarm.parser().parse_args([
            "solve", "--cwd", str(self.repo), "--team", "agy,claude,agy",
            "--topic", "proof-nokey", "--no-check", "--sign-proof", "--background", "update app",
        ])
        with mock.patch.object(comm, "board_key", return_value=None):
            with self.assertRaises(comm.CommError) as ctx:
                swarm.start("update app", self.repo, env.board_root(args.cwd), args)
        self.assertIn("--sign-proof", str(ctx.exception))

    def test_solo_cli_append_verify_explain_and_tamper(self):
        ledger = self.base / "solo.proof.jsonl"
        log_file = self.base / "check.log"
        log_file.write_text("OK\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = proof._cli([
                "append", str(ledger), "--phase", "check", "--actor", "solo-agent",
                "--repo", "demo-repo", "--cmd", "pytest", "--exit", "0",
                "--log", str(log_file), "--topic", "solo-1",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("seq=0 hash=", out.getvalue())

        out_ver = io.StringIO()
        with contextlib.redirect_stdout(out_ver):
            rc_ver = proof._cli(["verify", str(ledger), "--topic", "solo-1"])
        self.assertEqual(rc_ver, 0)
        self.assertIn("proof: VALID", out_ver.getvalue())

        out_exp = io.StringIO()
        with contextlib.redirect_stdout(out_exp):
            rc_exp = proof._cli(["explain", str(ledger), "--topic", "solo-1"])
        self.assertEqual(rc_exp, 0)
        self.assertIn("Proof Ledger: VALID", out_exp.getvalue())

        ledger.write_text(ledger.read_text(encoding="utf-8") + "bad\n", encoding="utf-8")
        out_bad = io.StringIO()
        with contextlib.redirect_stdout(out_bad):
            rc_bad = proof._cli(["verify", str(ledger), "--topic", "solo-1"])
        self.assertEqual(rc_bad, 1)
        self.assertIn("INVALID", out_bad.getvalue())

    def test_solo_cli_given_a_key_refuses_an_unsigned_ledger(self):
        def cli(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(comm, "board_key", return_value=b"k" * 32):
                return proof._cli([str(arg) for arg in args]), out.getvalue()

        key = ("--topic", "solo-2", "--sign-root", self.base)
        event = ("--phase", "check", "--actor", "solo", "--exit", "0")
        signed, forged = self.base / "signed.proof.jsonl", self.base / "forged.proof.jsonl"
        self.assertEqual(cli("append", signed, *event, *key)[0], 0)
        self.assertEqual(cli("append", forged, *event, "--topic", "solo-2")[0], 0)
        for command in ("verify", "explain"):
            self.assertEqual(cli(command, signed, *key)[0], 0)
            rc, text = cli(command, forged, *key)
            self.assertEqual(rc, 1)
            self.assertIn("missing required signature", text)

    def test_solo_cli_run_executes_command_and_records_observed_receipt(self):
        ledger = self.base / "run.proof.jsonl"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = proof._cli([
                "run", str(ledger), "--actor", "agy", "--repo", "demo", "--topic", "t-run",
                "--", sys.executable, "-c", "print('hello-proof')",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("exit=0", out.getvalue())

        out_fail = io.StringIO()
        with contextlib.redirect_stdout(out_fail):
            rc_fail = proof._cli([
                "run", str(ledger), "--actor", "agy", "--repo", "demo", "--topic", "t-run",
                "--", sys.executable, "-c", "import sys; sys.exit(3)",
            ])
        self.assertEqual(rc_fail, 3)
        self.assertIn("exit=3", out_fail.getvalue())

        ok, root, errors, records, _mode = proof.verify_with_records(ledger, topic="t-run")
        self.assertTrue(ok, errors)
        self.assertIsNotNone(root)
        self.assertEqual([r["exit"] for r in records], [0, 3])
        self.assertTrue(all(len(r["log_sha256"]) == 64 for r in records))

        help_proc = subprocess.run(
            [sys.executable, "-B", str(proof.__file__), "run", "--help"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("-- <cmd...>", help_proc.stdout)


if __name__ == "__main__":
    unittest.main()
