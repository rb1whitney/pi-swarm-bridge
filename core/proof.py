"""Append-only hash-chained proof ledger for in-flight swarm verification.

Default: unsigned SHA-256 chain (zero key management).
Opt-in signing: derive a topic-bound HMAC key via `derive_key(board_key, topic)`
to attach `hmac-sha256:...` signatures.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import comm

GENESIS = "0" * 64
HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z")
MAX_LEDGER_BYTES = 8 * 1024 * 1024
MAX_HASH_BYTES = 64 * 1024 * 1024
RESERVED_KEYS = frozenset({"seq", "ts", "prev_hash", "hash", "sig", "topic", "mode"})


def _canonical(obj: dict) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_bytes(data: bytes) -> str:
    return _sha256_hex(data)


def derive_key(board_key: bytes, topic: str) -> bytes:
    """Derive a domain-separated, topic-bound HMAC key from a board key."""
    if not isinstance(board_key, bytes) or not board_key:
        raise ValueError("board_key must be non-empty bytes")
    if not isinstance(topic, str) or not topic:
        raise ValueError("topic must be a non-empty string")
    return hmac.new(board_key, b"agent-comm-proof:v1:" + topic.encode("utf-8"), hashlib.sha256).digest()


def _cell(value: object, limit: int = 80) -> str:
    """Sanitize untrusted text for terminal and Markdown table cells."""
    text = comm._printable(str(value), limit=max(limit * 2, 160))
    text = " ".join(text.split())
    text = text.replace("\\", "\\\\").replace("|", "\\|").replace("`", "\\`")
    return text[:limit]


def _no_dup_pairs(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate JSON key: {k!r}")
        obj[k] = v
    return obj


def _read_regular_bytes(path: Path, limit: int) -> bytes:
    """Read a file without following a link, waiting on a pipe or reading more than `limit` bytes."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(str(path), flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"not a regular file: {path}")
        if st.st_size > limit:
            raise OSError(f"file exceeds {limit} bytes: {path}")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise OSError(f"file exceeds {limit} bytes: {path}")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def file_sha256(path: str | Path) -> str | None:
    p = Path(path)
    try:
        return _sha256_hex(_read_regular_bytes(p, MAX_HASH_BYTES))
    except OSError:
        return None


def _sign(key: bytes, payload: dict) -> str:
    return comm.SIG_PREFIX + hmac.new(key, _canonical(payload), hashlib.sha256).hexdigest()


@contextlib.contextmanager
def _lock_file(ledger_path: Path, exclusive: bool):
    """Hold the ledger's lock while the block runs. The lock is a file of its own, so the ledger is only ever
    appended."""
    comm._mkdir(ledger_path.parent)
    lock_path = ledger_path.with_suffix(ledger_path.suffix + ".lock")
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
    fd = os.open(str(lock_path), flags, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"lock path is not a regular file: {lock_path}")
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read_records_unlocked(path: Path) -> tuple[list[dict], list[str], bool]:
    """Read regular JSONL ledger strictly on '\\n'. Returns `(records, errors, had_trailing_newline)`."""
    if not path.exists() and not path.is_symlink():
        return [], [f"ledger not found: {_cell(path, 120)}"], True
    try:
        raw_bytes = _read_regular_bytes(path, MAX_LEDGER_BYTES)
    except OSError as exc:
        return [], [f"cannot read ledger: {_cell(exc, 120)}"], False
    if not raw_bytes:
        return [], [], True
    had_nl = raw_bytes.endswith(b"\n")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"invalid UTF-8: {_cell(exc.reason, 80)}"], had_nl

    records: list[dict] = []
    errors: list[str] = []
    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts = parts[:-1]
    for idx, line in enumerate(parts):
        if not line:
            errors.append(f"line {idx + 1}: unexpected blank line")
            continue
        try:
            obj = json.loads(line, object_pairs_hook=_no_dup_pairs)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"line {idx + 1}: invalid JSON ({_cell(exc, 80)})")
            continue
        if not isinstance(obj, dict):
            errors.append(f"line {idx + 1}: record is not an object")
            continue
        records.append(obj)
    return records, errors, had_nl


def _read_records(path: Path) -> tuple[list[dict], list[str]]:
    if not path.exists() and not path.is_symlink():
        return [], [f"ledger not found: {_cell(path, 120)}"]
    try:
        with _lock_file(path, exclusive=False):
            records, errors, _ = _read_records_unlocked(path)
            return records, errors
    except OSError as exc:
        return [], [f"cannot lock ledger: {_cell(exc, 120)}"]


def append(
    path: str | Path,
    event: dict,
    key: bytes | None = None,
    require_sig: bool = False,
    topic: str | None = None,
) -> dict:
    """Append one hash-chained event to `path` under exclusive lock and return the stored record."""
    if require_sig and key is None:
        raise ValueError("proof signing requested, but no board key is configured")
    if not isinstance(event, dict):
        raise ValueError("event must be a dict")
    clash = sorted(RESERVED_KEYS & set(event.keys()))
    if clash:
        raise ValueError(f"event contains reserved keys: {', '.join(clash)}")

    p = Path(path)
    with _lock_file(p, exclusive=True):
        prev_hash = GENESIS
        seq = 0
        if p.exists() or p.is_symlink():
            existing, read_errors, had_nl = _read_records_unlocked(p)
            if read_errors:
                raise ValueError(f"refusing to append to corrupt ledger: {'; '.join(read_errors)}")
            if existing and not had_nl:
                raise ValueError("refusing to append to ledger missing trailing newline")
            if existing:
                last = existing[-1]
                last_seq = last.get("seq")
                if not isinstance(last_seq, int) or isinstance(last_seq, bool):
                    raise ValueError("refusing to append: last record has invalid seq")
                last_hash = last.get("hash")
                if not isinstance(last_hash, str) or not HEX64_RE.fullmatch(last_hash):
                    raise ValueError("refusing to append: last record has invalid hash")
                last_mode = last.get("mode")
                if last_mode == "signed" and key is None:
                    raise ValueError("refusing to append unsigned record to a signed ledger")
                if last_mode == "unsigned" and key is not None:
                    raise ValueError("refusing to append signed record to an unsigned ledger")
                if topic is not None and last.get("topic") not in (None, topic):
                    raise ValueError("refusing to append record with mismatched topic")
                seq = last_seq + 1
                prev_hash = last_hash

        body = dict(event)
        body["seq"] = seq
        body["ts"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        body["prev_hash"] = prev_hash
        body["mode"] = "signed" if key is not None else "unsigned"
        if topic is not None:
            body["topic"] = topic

        canonical_body = _canonical(body)
        record = dict(body)
        record["hash"] = _sha256_hex(canonical_body)
        if key is not None:
            record["sig"] = _sign(key, record)

        line = (json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
        fd = os.open(str(p), flags, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise OSError(f"ledger path is not a regular file: {p}")
            view = memoryview(line)
            written = 0
            while written < len(view):
                n = os.write(fd, view[written:])
                if n <= 0:
                    raise OSError("short write appending proof ledger")
                written += n
            os.fsync(fd)
        finally:
            os.close(fd)
        return record


def _verify_records(
    records: list[dict],
    read_errors: list[str],
    key: bytes | None = None,
    require_sig: bool = False,
    allow_empty: bool = True,
    topic: str | None = None,
    expect_root: str | None = None,
) -> tuple[bool, str | None, list[str], str]:
    """Check the whole chain: (valid, root hash or None, errors, mode).

    Goes on after the first error, to name every broken record. What each option adds:
    - `require_sig`: an unsigned record is an error. A ledger that began as signed always requires it.
    - `expect_root`: the only way to notice that records were cut from the end, since a shorter chain is still
      valid.

    An unsigned ledger shows accidents and careless edits. Whoever can write the file can also rebuild its
    chain."""
    errors = list(read_errors)
    if errors:
        return False, None, errors, "invalid"
    if not records:
        if require_sig or not allow_empty:
            return False, None, ["ledger is empty"], "invalid"
        if expect_root is not None and not hmac.compare_digest(GENESIS, expect_root):
            return False, None, ["ledger root mismatch (empty ledger)"], "invalid"
        return True, GENESIS, [], "unsigned"

    expected_prev = GENESIS
    last_hash = GENESIS
    signed_count = 0
    unsigned_count = 0
    genesis_mode = records[0].get("mode")
    if genesis_mode == "signed":
        require_sig = True

    for idx, rec in enumerate(records):
        seq = rec.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq != idx:
            errors.append(f"seq {idx}: expected int seq={idx}, got {_cell(seq, 24)}")
        ts = rec.get("ts")
        if not isinstance(ts, str) or not ts:
            errors.append(f"seq {idx}: missing or invalid ts")
        phase = rec.get("phase")
        if not isinstance(phase, str) or not phase:
            errors.append(f"seq {idx}: missing or invalid phase")
        actor = rec.get("actor")
        if not isinstance(actor, str) or not actor:
            errors.append(f"seq {idx}: missing or invalid actor")
        if topic is not None and rec.get("topic") != topic:
            errors.append(f"seq {idx}: topic mismatch (expected {_cell(topic, 40)})")

        prev = rec.get("prev_hash")
        if not isinstance(prev, str) or not HEX64_RE.fullmatch(prev):
            errors.append(f"seq {idx}: invalid prev_hash format")
        elif not hmac.compare_digest(prev, expected_prev):
            errors.append(f"seq {idx}: broken prev_hash (expected {expected_prev[:12]}, got {prev[:12]})")

        body = {k: v for k, v in rec.items() if k not in ("hash", "sig")}
        try:
            actual_hash = _sha256_hex(_canonical(body))
        except (TypeError, ValueError) as exc:
            errors.append(f"seq {idx}: non-canonical record ({_cell(exc, 60)})")
            continue

        recorded_hash = rec.get("hash")
        if not isinstance(recorded_hash, str) or not HEX64_RE.fullmatch(recorded_hash):
            errors.append(f"seq {idx}: missing or invalid hash format")
        elif not hmac.compare_digest(recorded_hash, actual_hash):
            errors.append(f"seq {idx}: hash mismatch (expected {actual_hash[:12]}, got {recorded_hash[:12]})")

        if "sig" in rec:
            sig = rec.get("sig")
            if not isinstance(sig, str) or not sig.isascii() or not comm.SIG_RE.fullmatch(sig):
                errors.append(f"seq {idx}: invalid signature format")
                unsigned_count += 1
            elif key is None:
                errors.append(f"seq {idx}: signature present but no key provided to verify")
                signed_count += 1
            else:
                signed_payload = {k: v for k, v in rec.items() if k != "sig"}
                expected_sig = _sign(key, signed_payload)
                if not hmac.compare_digest(sig, expected_sig):
                    errors.append(f"seq {idx}: invalid signature")
                else:
                    signed_count += 1
        else:
            unsigned_count += 1
            if require_sig:
                errors.append(f"seq {idx}: missing required signature")

        expected_prev = (
            recorded_hash
            if (isinstance(recorded_hash, str) and HEX64_RE.fullmatch(recorded_hash))
            else actual_hash
        )
        last_hash = expected_prev

    if signed_count and unsigned_count:
        errors.append("mixed signed and unsigned records in ledger")
        mode = "mixed"
    elif signed_count and not unsigned_count:
        mode = "signed (hmac-sha256)"
    else:
        mode = "unsigned"

    if expect_root is not None:
        if not isinstance(expect_root, str) or not HEX64_RE.fullmatch(expect_root):
            errors.append("invalid --expect-root format (expected 64 hex chars)")
        elif not hmac.compare_digest(last_hash, expect_root):
            errors.append(f"ledger root mismatch (expected {expect_root[:12]}, got {last_hash[:12]})")

    if errors:
        return False, None, errors, mode
    return True, last_hash, [], mode


def verify_with_records(
    path: str | Path,
    key: bytes | None = None,
    require_sig: bool = False,
    allow_empty: bool = True,
    topic: str | None = None,
    expect_root: str | None = None,
) -> tuple[bool, str | None, list[str], list[dict], str]:
    """Single-read verification returning `(ok, root_hash, errors, records, mode)`."""
    p = Path(path)
    records, read_errors = _read_records(p)
    ok, root, errors, mode = _verify_records(
        records, read_errors, key=key, require_sig=require_sig,
        allow_empty=allow_empty, topic=topic, expect_root=expect_root,
    )
    return ok, root, errors, records, mode


def verify(
    path: str | Path,
    key: bytes | None = None,
    require_sig: bool = False,
    allow_empty: bool = True,
    topic: str | None = None,
    expect_root: str | None = None,
) -> tuple[bool, str | None, list[str]]:
    """Verify hash-chain continuity, digests, and optional HMAC signatures.

    Returns `(ok, ledger_root, errors)`. `ledger_root` is `None` whenever invalid.
    """
    ok, root, errors, _, _ = verify_with_records(
        path, key=key, require_sig=require_sig, allow_empty=allow_empty,
        topic=topic, expect_root=expect_root,
    )
    return ok, root, errors


def render_explain(ok: bool, root: str | None, errors: list[str], records: list[dict], mode: str) -> str:
    """The verdict, the root hash and one table row per event, ready to paste into a pull request."""
    status = "VALID" if ok else "INVALID"
    lines = [
        f"Proof Ledger: {status} ({_cell(mode, 40)}, {len(records)} events)",
        f"Root: {_cell(root or 'none', 64)}",
    ]
    if errors:
        lines.append("Errors:")
        lines.extend(f"- {_cell(e, 160)}" for e in errors)
    if records:
        lines.append("")
        lines.append("| Seq | Phase | Actor | Repo | Exit / Verdict | Hash | Detail |")
        lines.append("|---:|---|---|---|---|---|---|")
        for r in records:
            seq = _cell(r.get("seq", ""), 12)
            phase = _cell(r.get("phase", ""), 24)
            actor = _cell(r.get("actor", ""), 32)
            repo = _cell(r.get("repo") or "-", 32)
            outcome = r.get("outcome")
            if outcome is None:
                if "exit" in r and r["exit"] is not None:
                    outcome = f"exit {r['exit']}"
                elif r.get("verdict"):
                    outcome = str(r["verdict"])
                else:
                    outcome = "-"
            outcome_cell = _cell(outcome, 24)
            short_h = _cell(str(r.get("hash") or "")[:12], 16)
            detail = _cell(r.get("detail") or r.get("cmd") or r.get("diff_sha256") or "", 80)
            lines.append(f"| {seq} | {phase} | {actor} | {repo} | {outcome_cell} | `{short_h}` | {detail} |")
    return "\n".join(lines)


def explain(
    path: str | Path,
    key: bytes | None = None,
    require_sig: bool = False,
    allow_empty: bool = True,
    topic: str | None = None,
    expect_root: str | None = None,
) -> str:
    """Single-read deterministic proof timeline and PR table rendered from observed ledger events."""
    ok, root, errors, records, mode = verify_with_records(
        path, key=key, require_sig=require_sig, allow_empty=allow_empty,
        topic=topic, expect_root=expect_root,
    )
    return render_explain(ok, root, errors, records, mode)


def _git_diff_sha256(cwd: Path) -> str | None:
    """Return SHA-256 of `git diff HEAD` in cwd, or None if not in a git checkout with HEAD."""
    try:
        res = subprocess.run(
            ["git", "-C", str(cwd), "diff", "--no-color", "HEAD"],
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return _sha256_hex(res.stdout)


def _cli(argv: list[str] | None = None) -> int:
    """The command line for a ledger outside a run. Returns 1 when the ledger does not verify."""
    import argparse

    ap = argparse.ArgumentParser(description="Append, run, verify, or explain a hash-chained proof ledger.")
    sub = ap.add_subparsers(dest="cmd_name", required=True)

    p_app = sub.add_parser("append", help="append one self-reported event to a proof ledger")
    p_app.add_argument("ledger", type=Path)
    p_app.add_argument("--phase", required=True)
    p_app.add_argument("--actor", required=True)
    p_app.add_argument("--repo")
    p_app.add_argument("--cmd")
    p_app.add_argument("--exit", dest="exit_code", type=int)
    p_app.add_argument("--diff-sha256")
    p_app.add_argument("--log", type=Path, help="hash this regular log file into log_sha256")
    p_app.add_argument("--outcome")
    p_app.add_argument("--verdict")
    p_app.add_argument("--detail")
    p_app.add_argument("--topic")
    p_app.add_argument("--sign-root", type=Path, help="board root to derive topic-bound HMAC key via board.key")

    p_run = sub.add_parser(
        "run",
        help="execute a command without a shell and record its observed receipt",
        usage="%(prog)s [options] ledger -- <cmd...>",
        epilog="Example: proof.py run ledger.proof.jsonl --actor agy --repo app -- python3 -m unittest",
    )
    p_run.add_argument("ledger", type=Path)
    p_run.add_argument("--actor", required=True)
    p_run.add_argument("--repo")
    p_run.add_argument("--phase", default="check")
    p_run.add_argument("--cwd", type=Path, default=Path("."))
    p_run.add_argument("--topic")
    p_run.add_argument("--sign-root", type=Path, help="board root to derive topic-bound HMAC key via board.key")

    for name, help_text in (
        ("verify", "verify ledger integrity and print root hash"),
        ("explain", "verify and render PR proof table + root hash"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("ledger", type=Path)
        p.add_argument("--topic")
        p.add_argument("--require-sig", action="store_true")
        p.add_argument("--expect-root")
        p.add_argument("--sign-root", type=Path, help="board root to derive topic-bound HMAC key via board.key")
        if name == "explain":
            p.add_argument("--json", action="store_true")

    raw = list(sys.argv[1:] if argv is None else argv)
    run_cmd: list[str] = []
    if raw and raw[0] == "run" and "--" in raw:
        idx = raw.index("--")
        run_cmd = raw[idx + 1 :]
        raw = raw[:idx]
    args = ap.parse_args(raw)
    key = None
    if args.sign_root is not None:
        raw_key = comm.board_key(args.sign_root)
        if raw_key is None:
            print("proof: --sign-root specified, but no board key is configured", flush=True)
            return 1
        if not args.topic:
            print("proof: --topic is required when using --sign-root", flush=True)
            return 1
        key = derive_key(raw_key, args.topic)

    if args.cmd_name == "run":
        cmd = run_cmd
        if not cmd:
            print("proof: run requires a command after --", flush=True)
            return 1
        cwd = args.cwd.resolve()
        diff_sha = _git_diff_sha256(cwd)
        try:
            proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True)
        except OSError as exc:
            print(f"proof: cannot execute command: {_cell(exc, 200)}", flush=True)
            return 1
        combined = proc.stdout + proc.stderr
        event: dict[str, object] = {
            "phase": args.phase,
            "actor": args.actor,
            "cmd": " ".join(shlex.quote(part) for part in cmd),
            "exit": proc.returncode,
            "log_sha256": _sha256_hex(combined),
        }
        if args.repo:
            event["repo"] = args.repo
        if diff_sha is not None:
            event["diff_sha256"] = diff_sha
        if args.sign_root is None and comm.board_key(args.ledger.parent) is not None:
            print(
                "proof: note: board.key is configured; pass --sign-root <board_root> --topic <topic> to sign",
                file=sys.stderr,
            )
        try:
            rec = append(args.ledger, event, key=key, require_sig=bool(key), topic=args.topic)
        except (OSError, ValueError) as exc:
            print(f"proof: {_cell(exc, 200)}", flush=True)
            return 1
        print(f"seq={rec['seq']} exit={proc.returncode} hash={rec['hash']}")
        if proc.returncode != 0 and combined:
            tail = combined[-4096:].decode("utf-8", errors="replace")
            print(tail, file=sys.stderr, end="" if tail.endswith("\n") else "\n")
        return proc.returncode

    if args.cmd_name == "append":
        event: dict[str, object] = {"phase": args.phase, "actor": args.actor}
        for k, v in (
            ("repo", args.repo),
            ("cmd", args.cmd),
            ("exit", args.exit_code),
            ("diff_sha256", args.diff_sha256),
            ("outcome", args.outcome),
            ("verdict", args.verdict),
            ("detail", args.detail),
        ):
            if v is not None:
                event[k] = v
        if args.log is not None:
            digest = file_sha256(args.log)
            if digest is None:
                print(f"proof: cannot hash log file: {_cell(args.log, 120)}", flush=True)
                return 1
            event["log_sha256"] = digest
        if args.sign_root is None and comm.board_key(args.ledger.parent) is not None:
            print(
                "proof: note: board.key is configured; pass --sign-root <board_root> --topic <topic> to sign",
                file=sys.stderr,
            )
        try:
            rec = append(args.ledger, event, key=key, require_sig=bool(key), topic=args.topic)
        except (OSError, ValueError) as exc:
            print(f"proof: {_cell(exc, 200)}", flush=True)
            return 1
        print(f"seq={rec['seq']} hash={rec['hash']}")
        return 0

    ok, root, errors, records, mode = verify_with_records(
        args.ledger,
        key=key,
        # Whoever supplies a key expects signatures: an unsigned ledger must not pass
        require_sig=args.require_sig or key is not None,
        allow_empty=False,
        topic=args.topic,
        expect_root=args.expect_root,
    )
    if args.cmd_name == "explain":
        if args.json:
            print(json.dumps({
                "ok": ok, "mode": mode, "signed": mode.startswith("signed"),
                "root": root, "errors": errors, "events": records,
            }))
        else:
            print(render_explain(ok, root, errors, records, mode))
    else:
        print(f"proof: {'VALID' if ok else 'INVALID'} mode={_cell(mode, 32)} root={_cell(root or 'none', 64)}")
        for err in errors:
            print(f"- {_cell(err, 160)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
