#!/usr/bin/env python3
"""agent-comm-protocol (schema 1): file-per-message board shared by Claude, agy and pi.

Sole reader/writer of the board. Stdlib only so every harness runs identical
code. Spec: PROTOCOL.md. Schema: message.schema.json.
"""
import argparse
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
REQUIRED = ("schema", "id", "seq", "topic", "ts", "from", "to", "type", "origin", "reply_to")
TYPES = ("brief", "reply", "proposal", "decision", "handoff", "blocker", "done", "ack", "handshake", "shutdown")
STATES = ("waiting", "working", "stopped", "blocked")
ROLES = ("lead", "member", "peer")
MAX_BODY = 64 * 1024
MAX_TO = 64
MAX_OWNED = 256
MAX_OWNED_LEN = 512
MIN_INTERVAL = 0.1
LOCK_TIMEOUT = 15.0
LOCK_STALE = 30.0
NAME_RE = re.compile(r"\A[a-z][a-z0-9_-]{0,31}\Z")
TOPIC_RE = re.compile(r"\A[a-z0-9][a-z0-9_-]{0,63}\Z")
ID_RE = re.compile(r"\A[0-9]{3,}-[a-z][a-z0-9_-]{0,31}\Z")
MSG_GLOB = "[0-9]*.md"
OPTIONAL = ("sig",)
DERIVED = ("sig_status",)  # added by read, never stored
SIG_PREFIX = "hmac-sha256:"
SIG_RE = re.compile(r"\Ahmac-sha256:[0-9a-f]{64}\Z")
DEFAULT_KEY_FILE = "~/.config/agent-comm/board.key"
DEFAULT_STATE_DIR = "~/.cache/agent-comm/state"
MAX_FILE = MAX_BODY + 8192
MAX_FILES = 20000
CLAIM_RE = re.compile(r"\A[0-9]{1,12}\Z")
SYNC_MARKERS = ("onedrive", "dropbox", "google drive", "googledrive", "icloud")
MAX_NATIVE = 16 * 1024 * 1024
MENTION_RE = re.compile(r"(?<![\w@])@([a-z][a-z0-9_-]{0,31})(?![a-z0-9_-])")
# agy marks a shared-board message it relays into its native board with this, so it never comes back.
RELAY_MARK = "[comm "
DEFAULT_PEERS = ("claude", "pi", "human")

HELP_EPILOG = """environment variables:
  AGENT_COMM_ROOT   board root directory (default: .agent/comm)
  AGENT_COMM_LOCK   seq claim lock strategy: excl (default) or mkdir
  AGENT_COMM_INDEX  optional extra path updated with INDEX.md on every post
  AGENT_COMM_KEY_FILE  HMAC board key (default: ~/.config/agent-comm/board.key)
  AGENT_COMM_STATE  consumer cursor dir, kept off the board (default: ~/.cache/agent-comm/state)
  AGENT_COMM_HOOKS  0 turns the agy inbox hook off (agy_hook.py)

exit codes:
  0   ok (or bridge-ack --check: forward)
  1   refused (lead claim/release/show) or bridge-ack --check: drop
  2   wait timeout (or CLI argument syntax error)
  64  usage or validation error
"""


class CommError(Exception):
    pass


def _check(cond, msg):
    if not cond:
        raise CommError(msg)


def _match(regex, v):
    return isinstance(v, str) and "\n" not in v and "\r" not in v and regex.fullmatch(v) is not None


def _name(v, field):
    _check(_match(NAME_RE, v), f"invalid {field}: {v!r}")
    return v


def _mkdir(path):
    """Create directory (and any missing parents) with mode 0o700."""
    path = Path(path)
    missing = []
    cur = path
    while not cur.exists():
        missing.append(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    for d in reversed(missing):
        try:
            os.mkdir(d, 0o700)
            os.chmod(d, 0o700)
        except FileExistsError:
            pass


def _init_topic(tdir):
    _mkdir(tdir)
    # Boards usually sit inside a repository; ignoring themselves keeps them out of the user's git status.
    try:
        fd = os.open(tdir.parent / ".gitignore", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError:
        pass
    else:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write("*\n")
    _mkdir(tdir / ".claims")
    _mkdir(tdir / "roster")


@contextmanager
def _file_lock(lock_path, timeout=LOCK_TIMEOUT, stale=LOCK_STALE):
    """Cross-process atomic O_EXCL lockfile with bounded retry and stale break."""
    lock_path = Path(lock_path)
    _mkdir(lock_path.parent)
    deadline = time.monotonic() + timeout
    delay = 0.005
    while True:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                os.write(fd, f"{os.getpid()} {time.time():.3f}\n".encode("ascii"))
            finally:
                os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > stale:
                    lock_path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise CommError(f"timed out waiting for lock {lock_path.name}") from None
            time.sleep(delay)
            delay = min(delay * 1.5, 0.05)
    try:
        yield
    finally:
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def _read_regular(path, limit=MAX_FILE):
    """Read a regular file without following a symlink or blocking on a FIFO, capped at limit bytes."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        _check(stat.S_ISREG(st.st_mode), f"{Path(path).name} is not a regular file")
        _check(st.st_size <= limit, f"{Path(path).name} exceeds {limit} bytes")
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(limit + 1)
    finally:
        os.close(fd)
    _check(len(raw) <= limit, f"{Path(path).name} exceeds {limit} bytes")
    return raw.decode("utf-8")


def _is_synced(path):
    # Case-insensitive on the resolved path: DrvFs paths match any case and a symlink can hide the target.
    return any(mark in str(Path(path).expanduser().resolve()).lower() for mark in SYNC_MARKERS)


def _read_json(path, retries=5):
    """Read a JSON file with bounded retry on transient decode races."""
    for i in range(retries):
        try:
            return json.loads(_read_regular(path))
        except FileNotFoundError:
            return None
        except OSError as e:
            raise CommError(f"unreadable {path.name}: {e}") from e
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            if i == retries - 1:
                raise CommError(f"corrupt JSON in {path.name}: {e}") from e
            time.sleep(0.01)
    return None


def validate(m):
    """Raise CommError unless `m` is a well-formed message. Strict on purpose: any program can write to the board,
    and names, ids and topics become file names."""
    keys = set(m) - {"body"} - set(OPTIONAL) - set(DERIVED)
    _check(keys == set(REQUIRED), f"frontmatter keys mismatch: {sorted(keys ^ set(REQUIRED))}")
    _check("sig" not in m or _match(SIG_RE, m["sig"]), "invalid sig")
    _check(m["schema"] == SCHEMA_VERSION, f"unsupported schema {m['schema']!r}")
    seq = m["seq"]
    _check(isinstance(seq, int) and not isinstance(seq, bool) and seq >= 1, "seq must be int >= 1")
    _check(_match(ID_RE, m["id"]), f"invalid id {m['id']!r}")
    _check(_match(TOPIC_RE, m["topic"]), f"invalid topic {m['topic']!r}")
    _name(m["from"], "from")
    _name(m["origin"], "origin")
    _check(m["id"] == f"{m['seq']:03d}-{m['from']}", "id must equal <seq>-<from>")
    to = m["to"]
    _check(isinstance(to, list) and to and len(set(to)) == len(to), "to must be non-empty unique list")
    _check(len(to) <= MAX_TO, f"to exceeds {MAX_TO} entries")
    for n in to:
        _name(n, "to")
    _check(m["type"] in TYPES, f"invalid type {m['type']!r}")
    _check(m["reply_to"] is None or _match(ID_RE, m["reply_to"]), "invalid reply_to")
    try:
        datetime.fromisoformat(m["ts"])
    except (TypeError, ValueError) as e:
        raise CommError(f"invalid ts {m['ts']!r}") from e


def _topic_dir(root, topic):
    _check(_match(TOPIC_RE, topic or ""), f"invalid topic {topic!r}")
    tdir = Path(root) / topic
    # A planted symlink would redirect every board write (messages, INDEX.md, roster) anywhere.
    for d in (tdir, tdir / "roster", tdir / ".claims"):
        _check(not d.is_symlink(), f"refusing symlinked board directory {d}")
    return tdir


def _state_dir(tdir):
    """Per-board, per-topic consumer state outside the board, so board writers cannot edit cursors."""
    base = Path(os.path.expanduser(os.environ.get("AGENT_COMM_STATE", DEFAULT_STATE_DIR)))
    board = hashlib.sha256(str(tdir.parent.resolve()).encode("utf-8")).hexdigest()[:16]
    return base / board / tdir.name


def _resolve_cursor(tdir, cursor):
    """Bare cursor names live in the state dir, off the board; explicit paths are used as given."""
    if cursor not in (".", "..") and "/" not in cursor and "\\" not in cursor:
        fname = cursor if cursor.endswith(".cursor") else f"{cursor}.cursor"
        return _state_dir(tdir) / fname
    return Path(cursor)


def _read_cursor(cur):
    try:
        return set(_read_regular(cur).split())
    except FileNotFoundError:
        return set()
    except OSError as e:
        raise CommError(f"unreadable cursor {cur}: {e}") from e


def _validate_archive(archive):
    """Accept only a plain relative path, because it is written into the index as a Markdown link."""
    _check(isinstance(archive, str) and archive.strip() != "", "archive path must be non-empty")
    _check(
        not any(c in archive for c in ("\n", "\r", "(", ")", "[", "]", ":")),
        f"invalid characters in archive path: {archive!r}",
    )
    p = Path(archive)
    _check(
        not p.is_absolute() and not archive.startswith(("/", "\\")),
        f"archive path must be relative: {archive!r}",
    )
    _check(
        ".." not in p.parts and "\\" not in archive,
        f"archive path must not traverse directories: {archive!r}",
    )
    return archive


def _get_archive(tdir):
    ap = tdir / ".archive"
    if not ap.exists():
        return None
    try:
        val = ap.read_text(encoding="utf-8").strip()
        return _validate_archive(val) if val else None
    except (OSError, CommError) as e:
        print(f"comm.py: warning: ignoring invalid .archive: {e}", file=sys.stderr)
        return None


def _read_body(body_file):
    try:
        if body_file and body_file != "-":
            with open(body_file, "rb") as f:
                raw = f.read(MAX_BODY + 1)
        else:
            raw = sys.stdin.buffer.read(MAX_BODY + 1)
    except OSError as e:
        raise CommError(f"cannot read body: {e}") from e
    _check(len(raw) <= MAX_BODY, f"body exceeds {MAX_BODY} bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise CommError(f"body is not valid UTF-8: {e}") from e


def _atomic_write(path, text):
    """Replace `path` in one step, readable by the user alone. A crash leaves the old file, never half of the new
    one."""
    # Readers glob only final names, so a randomized temp + rename never exposes a partial file.
    path = Path(path)
    _mkdir(path.parent)
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_name = tf.name
            tf.write(text)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _claim(tdir):
    """Reserve the next seq. Atomic create is the only cross-process lock."""
    claims = tdir / ".claims"
    _mkdir(claims)
    strategy = os.environ.get("AGENT_COMM_LOCK", "excl")
    _check(strategy in ("excl", "mkdir"), f"invalid AGENT_COMM_LOCK {strategy!r}")
    taken = [int(p.name) for p in claims.iterdir() if CLAIM_RE.fullmatch(p.name)]
    seq = max(taken, default=0) + 1
    for _ in range(10_000):
        path = claims / f"{seq:06d}"
        try:
            if strategy == "mkdir":
                os.mkdir(path, 0o700)
                os.chmod(path, 0o700)
            else:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            return seq
        except FileExistsError:
            seq += 1
    raise CommError("could not claim a sequence number")


def _key_path():
    return Path(os.path.expanduser(os.environ.get("AGENT_COMM_KEY_FILE", DEFAULT_KEY_FILE)))


def _check_key_location(path):
    # The key is what a synced or dropped-in file lacks; storing it where the board syncs defeats it.
    _check(not _is_synced(path), f"refusing key path inside a synced folder (OneDrive etc.): {path}")


def load_key():
    """Board HMAC key, or None when no key is configured. Loose permissions are an error."""
    path = _key_path()
    if not path.exists():
        return None
    _check_key_location(path)
    _check(path.stat().st_mode & 0o077 == 0, f"key file {path} must be mode 0600")
    try:
        key = bytes.fromhex(_read_regular(path, 4096).strip())
    except (ValueError, UnicodeDecodeError, OSError) as e:
        raise CommError(f"unreadable key file {path}: {e}") from e
    _check(len(key) >= 32, f"key file {path} holds fewer than 32 bytes")
    return key


def board_key(root):
    """The machine key bound to one board root, so a signed message replayed into another board fails."""
    key = load_key()
    if key is None:
        return None
    return hmac.new(key, b"agent-comm-board:" + str(Path(root).resolve()).encode("utf-8"), hashlib.sha256).digest()


def keygen():
    path = _key_path()
    _check_key_location(path)
    _check(not path.exists(), f"key already exists: {path} (remove it yourself to rotate)")
    _mkdir(path.parent)
    os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(secrets.token_hex(32) + "\n")
    return path


def _canonical(m):
    fields = {k: m[k] for k in REQUIRED}
    fields["body"] = m["body"]
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign(key, m):
    return SIG_PREFIX + hmac.new(key, _canonical(m), hashlib.sha256).hexdigest()


def sig_status(key, m):
    """valid | invalid | unsigned | nokey. Only "valid" proves a key holder wrote this exact message."""
    if key is None:
        return "nokey"
    if "sig" not in m:
        return "unsigned"
    return "valid" if hmac.compare_digest(m["sig"], sign(key, m)) else "invalid"


def _lead_sig(key, topic, rec):
    payload = json.dumps({"kind": "lead", "topic": topic, "name": rec.get("name"), "ts": rec.get("ts")},
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    return SIG_PREFIX + hmac.new(key, payload, hashlib.sha256).hexdigest()


def lead_sig_status(key, topic, rec):
    if key is None:
        return "nokey"
    if not isinstance(rec, dict) or not isinstance(rec.get("sig"), str):
        return "unsigned"
    return "valid" if hmac.compare_digest(rec["sig"], _lead_sig(key, topic, rec)) else "invalid"


def _dump(m):
    head = "\n".join(f"{k}: {json.dumps(m[k])}" for k in (*REQUIRED, *(k for k in OPTIONAL if k in m)))
    return f"---\n{head}\n---\n{m['body']}"


def parse(text):
    _check(text.startswith("---\n"), "missing frontmatter")
    head, sep, body = text[4:].partition("\n---\n")
    _check(sep, "unterminated frontmatter")
    m = {}
    for line in head.splitlines():
        k, colon, v = line.partition(": ")
        _check(colon, f"malformed frontmatter line: {line!r}")
        m[k] = json.loads(v)
    _check(not set(m) & set(DERIVED), f"stored message may not carry derived keys {DERIVED}")
    m["body"] = body
    validate(m)
    return m


def messages(tdir, skip_ids=None):
    """Every valid message of a topic, oldest first. A bad file is skipped with a warning, so one cannot hide the
    rest.

    Does not check signatures: callers that act on a message must also ask `trusted`."""
    if not tdir.is_dir():
        return []
    out = []
    paths = sorted(tdir.glob(MSG_GLOB))
    if len(paths) > MAX_FILES:
        print(f"comm.py: warning: {len(paths)} message files; reading the newest {MAX_FILES}", file=sys.stderr)
        paths = paths[-MAX_FILES:]
    for p in paths:
        if skip_ids and p.stem in skip_ids:
            continue
        try:
            m = parse(_read_regular(p))
            # A file must be what it claims: its own name and its own topic. A copy that is not
            # (renamed, or replayed from another topic) is skipped, never shown or reported.
            _check(p.stem == m["id"], f"file name does not match id {m['id']!r}")
            _check(m["topic"] == tdir.name, f"topic {m['topic']!r} does not match directory")
            out.append(m)
        except (CommError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
            print(_printable(f"comm.py: warning: skipping corrupt message {p.name}: {e}"), file=sys.stderr)
    return sorted(out, key=lambda m: m["seq"])


def trusted(key, m):
    """With a key, only valid signatures are trusted; without one the board is local-trust only."""
    return key is None or sig_status(key, m) == "valid"


def addressed(m, name):
    return name is None or name in m["to"] or "all" in m["to"]


def post(root, topic, frm, to, typ, body, reply_to=None, origin=None):
    """Write one new message and return its id.

    Everything is checked before a number is claimed, because a claimed number is never given out again."""
    tdir = _topic_dir(root, topic)
    _name(frm, "from")
    _check(len(body.encode("utf-8")) <= MAX_BODY, f"body exceeds {MAX_BODY} bytes")
    m = {
        "schema": SCHEMA_VERSION,
        "seq": 0,
        "id": "",
        "topic": topic,
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "from": frm,
        "to": to,
        "type": typ,
        "origin": origin or frm,
        "reply_to": reply_to,
        "body": body,
    }
    validate({**m, "seq": 1, "id": f"001-{frm}"})  # reject bad input before claiming a seq
    key = board_key(root)  # fail on a misconfigured key before claiming a seq
    _init_topic(tdir)
    seq = _claim(tdir)
    m.update(seq=seq, id=f"{seq:03d}-{frm}")
    if key is not None:
        m["sig"] = sign(key, m)
    _atomic_write(tdir / f"{m['id']}.md", _dump(m))
    return m["id"]


def index(tdir, topic, archive=None):
    """The whole topic as one Markdown page, with the signature status of every message."""
    if archive is not None:
        _validate_archive(archive)
    lines = [
        f"<!-- GENERATED by comm.py index (topic {topic}); do not edit, post via comm.py -->",
        f"# agent-comm-protocol: {topic}",
        f"Archive: [{archive}]({archive})" if archive else "",
        "",
    ]
    key = board_key(tdir.parent)
    for m in messages(tdir):
        to = ", ".join("@" + n for n in m["to"])
        lines += [
            f"### [{m['id']}] {m['ts']} | From: {m['from']} | To: {to} | Type: {m['type']}"
            f" | Sig: {sig_status(key, m)}",
            "",
            # Blockquote every body line so no body can start a line with a forged "### [id]" header.
            *[f"> {ln}".rstrip() for ln in m["body"].rstrip().splitlines()],
            "",
        ]
    return "\n".join(lines) + "\n"


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _age_seconds(ts_str):
    """Seconds since an aware ISO-8601 ts, or None when it cannot be compared."""
    try:
        ts = datetime.fromisoformat(ts_str)
    except (TypeError, ValueError):
        return None
    if ts.tzinfo is None:
        return None
    return (datetime.now().astimezone() - ts).total_seconds()


# Marks that turn text around or hide in it, so that what a person reads is not what is stored.
HIDDEN = "\u061c\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f"


# Color and cursor codes, whole, so that no "[31m" is left behind. \x9b is ESC [ in a single character.
_SEQUENCE_RE = re.compile(r"(?:\x1b\[|\x9b)[0-9;?]*[ -/]*[@-~]")


def text_only(text):
    """Text of several lines, safe to draw: line breaks and tabs stay; color codes, control characters and characters
    that hide or reorder text go. The one place that decides this for board text.

    Other terminal sequences lose their control characters but keep their payload, which can be any text: dropping it
    would let an agent write something into a plan that other agents read and the user never sees."""
    return re.sub(rf"[\x00-\x08\x0b-\x1f\x7f-\x9f{HIDDEN}]", "", _SEQUENCE_RE.sub("", str(text or "")))


def _printable(text, limit=512):
    """Strip control characters (incl. ANSI/OSC escapes' ESC) from unsigned text shown to people or models."""
    return re.sub(rf"[\x00-\x1f\x7f-\x9f{HIDDEN}]", "", str(text))[:limit]


def _format_age(ts_str):
    try:
        sec = max(0, int((datetime.now().astimezone() - datetime.fromisoformat(ts_str)).total_seconds()))
    except (TypeError, ValueError):
        return "?"
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m{sec % 60}s"
    if sec < 86400:
        return f"{sec // 3600}h{(sec % 3600) // 60}m"
    return f"{sec // 86400}d{(sec % 86400) // 3600}h"


def write_roster(tdir, name, state=None, owned=None, role=None):
    """Update one agent's roster entry and its time. Fields left at None keep their value, so a call with only a
    name is a heartbeat."""
    _name(name, "name")
    if state is not None:
        _check(state in STATES, f"invalid state {state!r}")
    if owned is not None:
        _check(isinstance(owned, list) and len(owned) <= MAX_OWNED,
               f"owned must be a list of at most {MAX_OWNED} entries")
        for o in owned:
            _check(isinstance(o, str) and len(o) <= MAX_OWNED_LEN,
                   f"owned entry exceeds {MAX_OWNED_LEN} chars")
            _check(o.strip().lower() != "none",
                   'invalid --owned value "none"; pass --owned "" to clear')
    if role is not None:
        _check(role in ROLES, f"invalid role {role!r}")
    _init_topic(tdir)
    rdir = tdir / "roster"
    path = rdir / f"{name}.json"
    with _file_lock(rdir / f".{name}.lock"):
        default = {"name": name, "state": "waiting", "owned": [], "role": "peer"}
        rec = _read_json(path)
        if not isinstance(rec, dict):
            rec = default
        rec.setdefault("role", "peer")
        if state is not None:
            rec["state"] = state
        if owned is not None:
            rec["owned"] = owned
        if role is not None:
            rec["role"] = role
        rec["ts"] = _now()
        _atomic_write(path, json.dumps(rec, indent=1) + "\n")
        return rec


def wait(tdir, name, interval, timeout, follow, cursor=None, heartbeat=None, types=None):
    """Poll until a message for `name` arrives and print its id, never its text. Returns 0 when found, 2 on a
    timeout.

    With `follow` it keeps going after each message. Messages the board key does not vouch for are ignored."""
    want_types = None
    if types:
        want_types = {t.strip() for t in types.split(",") if t.strip()}
        _check(bool(want_types) and want_types.issubset(TYPES), f"invalid --type filter: {types!r}")
    _check(
        isinstance(interval, (int, float))
        and not isinstance(interval, bool)
        and math.isfinite(interval)
        and interval >= MIN_INTERVAL,
        f"interval must be finite and >= {MIN_INTERVAL}: {interval!r}",
    )
    _check(
        isinstance(timeout, (int, float))
        and not isinstance(timeout, bool)
        and math.isfinite(timeout)
        and timeout >= 0,
        f"timeout must be finite and >= 0: {timeout!r}",
    )
    # With a cursor, "seen" is what the consumer already read, so messages that
    # landed between its last read and this re-arm are still reported.
    if cursor:
        seen = _read_cursor(_resolve_cursor(tdir, cursor))
    else:
        seen = {m["id"] for m in messages(tdir)}
    key = board_key(tdir.parent)
    deadline = time.monotonic() + timeout if timeout else None
    while True:
        if heartbeat:
            write_roster(tdir, heartbeat)
        for m in messages(tdir, skip_ids=seen):
            seen.add(m["id"])
            if (
                addressed(m, name)
                and m.get("from") != name
                and (want_types is None or m.get("type") in want_types)
                and trusted(key, m)
            ):
                print(f"NEW {m['id']} from={m['from']} type={m['type']}", flush=True)
                if not follow:
                    return 0
        if deadline and time.monotonic() >= deadline:
            return 2
        time.sleep(interval)


def bridge_check(tdir, target, mid):
    _name(target, "target")
    _check(_match(ID_RE, mid or ""), f"invalid id {mid!r}")
    msg = next((m for m in messages(tdir) if m["id"] == mid), None)
    _check(msg is not None, f"unknown id {mid}")
    ledger = tdir / ".bridged"
    done = set(ledger.read_text(encoding="utf-8").split("\n")) if ledger.exists() else set()
    return msg["origin"] != target and f"{target} {mid}" not in done


def _read_native(path):
    """Read agy's native board.jsonl: a regular file this user owns that nobody else can write."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        _check(stat.S_ISREG(st.st_mode), f"{path} is not a regular file")
        # Bridged posts get signed as --as; a board others can write would let them sign through us.
        _check(st.st_uid == os.geteuid(), f"{path} is not owned by this user")
        _check(not st.st_mode & (stat.S_IWGRP | stat.S_IWOTH), f"{path} is writable by others")
        _check(st.st_size <= MAX_NATIVE, f"{path} exceeds {MAX_NATIVE} bytes")
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(MAX_NATIVE + 1)
    finally:
        os.close(fd)
    out = []
    for ln in raw.decode("utf-8", errors="replace").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if (
            isinstance(d, dict)
            and isinstance(d.get("seq"), int)
            and not isinstance(d.get("seq"), bool)
            and isinstance(d.get("text"), str)
            and _match(NAME_RE, str(d.get("agent", "")))
        ):
            out.append(d)
    return out


def _native_type(text):
    head = text.lstrip().lower()
    if head.startswith("[done]"):
        return "done"
    if head.startswith(("[blocked]", "[blocker]", "[stall]")):
        return "blocker"
    # Never handoff, shutdown or decision: a bridged post carries no authority on the shared board.
    return "reply"


def bridge_native(root, topic, native, as_name="agy", follow=False, interval=2.0, timeout=None, from_start=False,
                  origin="agy-swarm"):
    """Forward agy native-board posts that @mention a shared-board peer onto topic, as as_name."""
    _name(as_name, "as")
    _name(origin, "origin")
    tdir = _topic_dir(root, topic)
    native = Path(native).expanduser()
    state = _state_dir(tdir) / f"native-{hashlib.sha256(str(native.resolve()).encode()).hexdigest()[:16]}.seq"
    try:
        last = int(_read_regular(state).strip() or "0")
    except FileNotFoundError:
        last = None
    except (OSError, ValueError) as e:
        raise CommError(f"unreadable bridge state {state}: {e}") from e
    deadline = time.monotonic() + timeout if timeout else None
    while True:
        lines = _read_native(native) if native.exists() else []
        if last is None:
            # First run starts at the current end: native history is not news to the shared board.
            last = 0 if from_start else max((d["seq"] for d in lines), default=0)
            _atomic_write(state, f"{last}\n")
        natives = {d["agent"] for d in lines} | {as_name}
        peers = set(DEFAULT_PEERS)
        if (tdir / "roster").is_dir():
            peers |= {f.stem for f in (tdir / "roster").glob("*.json") if _match(NAME_RE, f.stem)}
        for d in sorted((d for d in lines if d["seq"] > last), key=lambda d: d["seq"]):
            text = d["text"]
            targets = sorted({n for n in MENTION_RE.findall(text) if n in peers and n not in natives})
            if targets and RELAY_MARK not in text:
                note = f"(agy native board: {d['agent']} #{d['seq']} at {d.get('time', '?')})\n\n"
                body = note + text[: MAX_BODY - len(note.encode("utf-8")) - 1024]
                while len(body.encode("utf-8")) > MAX_BODY:
                    body = body[:-1024]
                # origin matches the inbound guard (bridge-ack --target agy-swarm), so it is never relayed back.
                mid = post(root, topic, as_name, targets, _native_type(text), body, origin=origin)
                print(f"BRIDGED native#{d['seq']} {d['agent']} -> {mid} to={','.join(targets)}", flush=True)
            # Recorded after the post: a crash in between repeats one post rather than losing it.
            last = d["seq"]
            _atomic_write(state, f"{last}\n")
        if not follow or (deadline and time.monotonic() >= deadline):
            return 0
        time.sleep(interval)


def lead(tdir, action, name=None, stale_after=None):
    """Single lead per topic. Returns (exit_code, payload)."""
    if stale_after is not None:
        _check(
            isinstance(stale_after, (int, float))
            and not isinstance(stale_after, bool)
            and math.isfinite(stale_after)
            and stale_after > 0,
            f"stale_after must be finite and > 0: {stale_after!r}",
        )
    path = tdir / ".lead"
    key = board_key(tdir.parent)

    def _new(n):
        rec = {"name": n, "ts": _now()}
        if key is not None:
            rec["sig"] = _lead_sig(key, tdir.name, rec)
        return rec

    if action == "show":
        holder = _read_json(path)
        if not isinstance(holder, dict):
            return 1, None
        return 0, {**holder, "sig_status": lead_sig_status(key, tdir.name, holder)}
    _name(name, "name")
    if action == "release":
        if not tdir.is_dir():
            return 1, None
        with _file_lock(tdir / ".lead.lock"):
            holder = _read_json(path)
            if not isinstance(holder, dict) or holder.get("name") != name:
                return 1, holder
            path.unlink(missing_ok=True)
            return 0, None
    _init_topic(tdir)
    with _file_lock(tdir / ".lead.lock"):
        holder = _read_json(path)
        if not isinstance(holder, dict):
            rec = _new(name)
            _atomic_write(path, json.dumps(rec) + "\n")
            return 0, rec
        if holder.get("name") == name:
            if key is not None and lead_sig_status(key, tdir.name, holder) != "valid":
                rec = _new(name)
                _atomic_write(path, json.dumps(rec) + "\n")
                return 0, rec
            return 0, holder
        if stale_after is None:
            return 1, holder
        last = holder.get("ts")
        holder_name = holder.get("name")
        if holder_name and _match(NAME_RE, holder_name):
            rp = tdir / "roster" / f"{holder_name}.json"
            try:
                rrec = _read_json(rp)
                if isinstance(rrec, dict) and rrec.get("ts"):
                    last = rrec["ts"]
            except CommError as e:
                print(f"comm.py: warning: {e}; using .lead timestamp", file=sys.stderr)
        age = _age_seconds(last)
        if age is None:
            # Liveness unreadable (missing, malformed or naive ts): the claimer asked for a
            # staleness bound, and a holder that cannot prove it is alive does not meet it.
            print(f"comm.py: warning: unreadable lead ts {last!r}; treating holder as stale", file=sys.stderr)
        elif age <= stale_after:
            return 1, holder
        rec = _new(name)
        _atomic_write(path, json.dumps(rec) + "\n")
        return 0, rec


def status(tdir, topic):
    """Return summary dict of lead, roster, and messages for a topic."""
    holder = None
    try:
        holder = _read_json(tdir / ".lead")
    except CommError as e:
        print(f"comm.py: warning: {e}", file=sys.stderr)
    roster = []
    rdir = tdir / "roster"
    if rdir.is_dir():
        for rp in sorted(rdir.glob("*.json")):
            try:
                rec = _read_json(rp)
            except CommError as e:
                print(f"comm.py: warning: {e}", file=sys.stderr)
                continue
            if not isinstance(rec, dict):
                continue
            # Roster files are unsigned and shown to models: keep only well-formed, printable values.
            owned = rec.get("owned", [])
            if not isinstance(owned, list):
                owned = []
            roster.append({
                "name": rp.stem if not _match(NAME_RE, rec.get("name")) else rec["name"],
                "role": rec.get("role") if rec.get("role") in ROLES else "peer",
                "state": rec.get("state") if rec.get("state") in STATES else "unknown",
                "ts": rec.get("ts") if isinstance(rec.get("ts"), str) else None,
                "age": _format_age(rec.get("ts")),
                "owned": [_printable(o) for o in owned if isinstance(o, str)][:MAX_OWNED],
            })
    msgs = messages(tdir)
    key = board_key(tdir.parent)
    if isinstance(holder, dict) and _match(NAME_RE, holder.get("name")):
        holder = {"name": holder["name"], "ts": holder.get("ts"),
                  "sig_status": lead_sig_status(key, tdir.name, holder)}
    else:
        holder = None
    return {
        "topic": topic,
        "lead": holder,
        "roster": roster,
        "messages": len(msgs),
        "latest_id": msgs[-1]["id"] if msgs else None,
    }


def _print_status(info):
    """Print who leads, how many messages there are, and the roster as a table."""
    print(f"Topic: {info['topic']}")
    holder = info["lead"]
    if isinstance(holder, dict) and holder.get("name"):
        sig = holder.get("sig_status", "unknown")
        print(f"Lead: {holder['name']} ({_format_age(holder.get('ts'))} ago, sig={sig})")
    else:
        print("Lead: none")
    if info["latest_id"]:
        print(f"Messages: {info['messages']} (latest: {info['latest_id']})")
    else:
        print(f"Messages: {info['messages']}")
    roster = info["roster"]
    if not roster:
        print("Roster: (empty)")
        return
    headers = ("NAME", "ROLE", "STATE", "AGE", "OWNED")
    rows = [
        (r["name"], r["role"], r["state"], r["age"], ",".join(r["owned"]) if r["owned"] else "-")
        for r in roster
    ]
    widths = [max(len(h), *(len(row[i]) for row in rows)) for i, h in enumerate(headers)]
    print("Roster:")
    print("  " + "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip())
    for row in rows:
        print("  " + "  ".join(row[i].ljust(widths[i]) for i in range(len(headers))).rstrip())


def main(argv=None):
    """The command line of the board. Bad input ends with a message and exit 64, not a traceback."""
    ap = argparse.ArgumentParser(
        prog="comm.py",
        description=__doc__,
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--root",
        default=os.environ.get("AGENT_COMM_ROOT", ".agent/comm"),
        help="board root directory (default: $AGENT_COMM_ROOT or .agent/comm)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub_help = {
        "init": "initialize a topic directory (also done automatically on post/roster/lead claim)",
        "post": "post a new immutable message to a topic",
        "read": "read messages from a topic (optionally advancing a cursor)",
        "index": "generate a read-only Markdown index of a topic",
        "status": "show topic lead, roster table, and message summary",
        "wait": "poll for new messages addressed to a recipient",
        "roster": "update an agent's roster state, owned files, or role",
        "bridge-ack": "check or record cross-board bridge forwarding (loop guard)",
        "lead": "claim, release, or show the single topic lead",
        "ack": "mark one or more message ids as seen in a cursor file",
        "bridge-native": "forward agy native-board posts that @mention a shared-board peer onto this topic",
    }
    for c, h in sub_help.items():
        p = sub.add_parser(c, help=h, description=h)
        p.add_argument("--topic", required=True, help="topic name (lowercase alnum, _ or -)")
        if c == "post":
            p.add_argument("--from", dest="frm", required=True, help="sender agent name")
            p.add_argument("--to", required=True, help=f"comma-separated names or 'all' (max {MAX_TO})")
            p.add_argument("--type", required=True, choices=TYPES, help="message type")
            p.add_argument("--reply-to", help="optional message id being replied to")
            p.add_argument("--origin", help="authoring harness name (default: --from)")
            p.add_argument("--body-file", help="path to UTF-8 body file, or '-' for stdin (default: stdin)")
        elif c == "read":
            p.add_argument("--to", help="only messages addressed to this name (includes 'all')")
            p.add_argument("--since", type=int, default=0, help="only messages with seq > SINCE")
            p.add_argument("--json", action="store_true", help="output JSON array")
            p.add_argument("--full", action="store_true", help="print full markdown message bodies (quoted)")
            p.add_argument("--all", action="store_true",
                           help="also show unsigned/invalid messages when a key exists (marked by Sig)")
            p.add_argument("--from", dest="frm", help="only messages from this name")
            p.add_argument(
                "--cursor",
                help="seen-id cursor file (bare name resolves off-board under $AGENT_COMM_STATE; see cursor-path)",
            )
            p.add_argument("--limit", type=int, help="return and advance cursor by at most N messages")
        elif c == "index":
            p.add_argument("--out", required=True, help="output Markdown path")
            p.add_argument("--archive", help="safe relative path linked from the index header")
        elif c == "status":
            p.add_argument("--json", action="store_true", help="output JSON summary")
        elif c == "wait":
            p.add_argument("--to", required=True, help="recipient name to watch for")
            p.add_argument("--interval", type=float, default=2.0, help=f"poll interval in seconds (>= {MIN_INTERVAL})")
            p.add_argument("--timeout", type=float, default=0, help="seconds; 0 = forever; exit 2 on timeout")
            p.add_argument("--follow", action="store_true", help="emit every new message, never exit")
            p.add_argument(
                "--cursor",
                help="treat ids in this file as seen (not modified; bare name resolves under $AGENT_COMM_STATE)",
            )
            p.add_argument("--heartbeat", help="roster name whose ts is refreshed every poll")
            p.add_argument("--type", dest="types", help="optional comma-separated message types to wake on")
        elif c == "roster":
            p.add_argument("--name", required=True, help="agent name")
            p.add_argument("--state", required=True, choices=STATES, help="agent state")
            p.add_argument(
                "--owned",
                help=(
                    f"comma-separated owned paths (pass '' to clear; "
                    f"max {MAX_OWNED} items, {MAX_OWNED_LEN} chars each)"
                ),
            )
            p.add_argument("--role", choices=ROLES, help="agent role")
        elif c == "bridge-ack":
            p.add_argument("--target", required=True, help="target board/harness name")
            p.add_argument("--id", required=True, help="message id")
            p.add_argument("--check", action="store_true", help="exit 0 = forward, 1 = drop")
        elif c == "ack":
            p.add_argument("--cursor", required=True, help="cursor name or file path to update")
            p.add_argument(
                "--id", dest="ids", action="append", required=True, help="message id to mark seen (repeatable)"
            )
        elif c == "lead":
            p.add_argument("action", choices=("claim", "release", "show"), help="lead action")
            p.add_argument("--name", help="agent name (required for claim and release)")
            p.add_argument(
                "--stale-after",
                type=float,
                help="seconds (> 0, finite) of holder roster silence before takeover",
            )
        if c == "bridge-native":
            p.add_argument("--native", required=True, help="agy board.jsonl (.../.system_generated/swarm/board.jsonl)")
            p.add_argument("--as", dest="as_name", default="agy", help="shared-board sender name (default: agy)")
            p.add_argument("--follow", action="store_true", help="keep forwarding until --timeout or Ctrl-C")
            p.add_argument("--interval", type=float, default=2.0, help=f"poll seconds (>= {MIN_INTERVAL})")
            p.add_argument("--timeout", type=float, help="stop following after this many seconds")
            p.add_argument("--from-start", action="store_true", help="first run forwards history too")
            p.add_argument("--origin", default="agy-swarm", help="origin tag for the loop guard (default: agy-swarm)")
    cp = sub.add_parser("cursor-path", help="print where a bare cursor name is stored (off the board)")
    cp.add_argument("--topic", required=True)
    cp.add_argument("--name", required=True)
    sub.add_parser("keygen", help="create the board HMAC key (0600, outside OneDrive)",
                   description="create the board HMAC key at $AGENT_COMM_KEY_FILE; refuses to overwrite")
    sub.add_parser("where", help="print the resolved board root directory",
                   description="print the resolved absolute path of the board root directory")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "keygen":
            print(keygen())
            return 0
        if a.cmd == "where":
            print(Path(a.root).expanduser().resolve())
            return 0
        if a.cmd == "cursor-path":
            _name(a.name, "name")
            print(_resolve_cursor(_topic_dir(a.root, a.topic), a.name))
            return 0
        if _is_synced(a.root):
            print(
                "comm.py: warning: board root is inside a synced folder; set AGENT_COMM_ROOT to local 0700 storage",
                file=sys.stderr,
            )
        tdir = _topic_dir(a.root, a.topic)
        if a.cmd == "init":
            _init_topic(tdir)
        elif a.cmd == "post":
            body = _read_body(a.body_file)
            _check("\n" not in a.to and "\r" not in a.to, f"invalid to: {a.to!r}")
            to = [t.strip() for t in a.to.split(",") if t.strip()]
            mid = post(a.root, a.topic, a.frm, to, a.type, body, a.reply_to, a.origin)
            print(mid)
            try:
                rendered = index(tdir, a.topic, _get_archive(tdir))
                _atomic_write(tdir / "INDEX.md", rendered)
                extra_idx = os.environ.get("AGENT_COMM_INDEX")
                if extra_idx:
                    _atomic_write(Path(extra_idx), rendered)
            except (OSError, CommError) as e:
                print(f"comm.py: warning: failed to update INDEX.md: {e}", file=sys.stderr)
        elif a.cmd == "read":
            if a.limit is not None:
                _check(a.limit > 0, f"--limit must be > 0: {a.limit!r}")
            if not tdir.is_dir():
                print(f"comm.py: warning: topic {a.topic!r} does not exist under {a.root}", file=sys.stderr)
            key = board_key(a.root)  # before the cursor moves, so a key error loses nothing
            got = [
                m for m in messages(tdir)
                if m["seq"] > a.since and addressed(m, a.to) and (a.frm is None or m["from"] == a.frm)
            ]
            for m in got:
                m["sig_status"] = sig_status(key, m)
            if not a.all:
                # With a key, untrusted text never reaches a reader unless asked for by --all.
                trusted_got = [m for m in got if m["sig_status"] in ("valid", "nokey")]
                hidden = len(got) - len(trusted_got)
                if hidden:
                    print(
                        f"comm.py: warning: {hidden} untrusted message(s) hidden on {a.topic} (pass --all to inspect)",
                        file=sys.stderr,
                    )
                got = trusted_got
            if a.cursor and got:
                # Seen-id set, not max seq: a lower seq can land after a higher one.
                cur = _resolve_cursor(tdir, a.cursor)
                with _file_lock(Path(f"{cur}.lock")):
                    seen = _read_cursor(cur)
                    got = [m for m in got if m["id"] not in seen]
                    if a.limit is not None:
                        got = got[:a.limit]
                    if got:
                        _mkdir(cur.parent)
                        _atomic_write(cur, "\n".join(sorted(seen | {m["id"] for m in got})) + "\n")
            elif a.limit is not None:
                got = got[:a.limit]
            if a.json:
                print(json.dumps(got, indent=1))
            elif a.full:
                for m in got:
                    to = ", ".join("@" + n for n in m["to"])
                    print(f"### [{m['id']}] {m['ts']} | From: {m['from']} | To: {to} | Type: {m['type']}"
                          f" | Sig: {m['sig_status']}")
                    if m.get("reply_to"):
                        print(f"Reply-To: {m['reply_to']}")
                    print()
                    # Quoted like index: a body line can never pass for a message header.
                    for ln in m["body"].rstrip().splitlines():
                        print(f"> {ln}".rstrip())
                    print()
            else:
                for m in got:
                    print(f"{m['id']} {m['from']} -> {','.join(m['to'])} [{m['type']}] sig={m['sig_status']}")
        elif a.cmd == "index":
            if a.archive is not None:
                archive = _validate_archive(a.archive)
                _atomic_write(tdir / ".archive", archive + "\n")
            else:
                archive = _get_archive(tdir)
            _atomic_write(Path(a.out), index(tdir, a.topic, archive))
        elif a.cmd == "status":
            info = status(tdir, a.topic)
            if a.json:
                print(json.dumps(info, indent=1))
            else:
                _print_status(info)
        elif a.cmd == "wait":
            _name(a.to, "to")
            return wait(tdir, a.to, a.interval, a.timeout, a.follow, a.cursor, a.heartbeat, a.types)
        elif a.cmd == "roster":
            owned = None if a.owned is None else [o for o in a.owned.split(",") if o]
            write_roster(tdir, a.name, a.state, owned, a.role)
        elif a.cmd == "ack":
            for mid in a.ids:
                _check(_match(ID_RE, mid), f"invalid id {mid!r}")
            cur = _resolve_cursor(tdir, a.cursor)
            with _file_lock(Path(f"{cur}.lock")):
                seen = _read_cursor(cur)
                _mkdir(cur.parent)
                _atomic_write(cur, "\n".join(sorted(seen | set(a.ids))) + "\n")
        elif a.cmd == "lead":
            code, payload = lead(tdir, a.action, a.name, a.stale_after)
            if payload:
                print(json.dumps(payload))
            elif code != 0 and a.action == "show":
                print("comm.py: no lead", file=sys.stderr)
            return code
        elif a.cmd == "bridge-native":
            _check(math.isfinite(a.interval) and a.interval >= MIN_INTERVAL, f"--interval must be >= {MIN_INTERVAL}")
            _check(a.timeout is None or (math.isfinite(a.timeout) and a.timeout > 0), "--timeout must be > 0")
            try:
                return bridge_native(a.root, a.topic, a.native, a.as_name, a.follow, a.interval, a.timeout,
                                     a.from_start, a.origin)
            except KeyboardInterrupt:
                return 0
            except OSError as e:
                raise CommError(f"cannot read native board: {e}") from e
        elif a.cmd == "bridge-ack":
            _name(a.target, "target")
            _check(_match(ID_RE, a.id), f"invalid id {a.id!r}")
            _check(tdir.is_dir(), f"unknown id {a.id}")
            with _file_lock(tdir / ".bridged.lock"):
                ok = bridge_check(tdir, a.target, a.id)
                if a.check:
                    return 0 if ok else 1
                if ok:
                    ledger = tdir / ".bridged"
                    existing = ledger.read_text(encoding="utf-8") if ledger.exists() else ""
                    if existing and not existing.endswith("\n"):
                        existing += "\n"
                    _atomic_write(ledger, existing + f"{a.target} {a.id}\n")
    except CommError as e:
        print(f"comm.py: {e}", file=sys.stderr)
        return 64
    return 0


if __name__ == "__main__":
    sys.exit(main())
