"""A web page for the solves and board topics of one repository: one view for Claude, pi, Antigravity or a browser.

It listens on 127.0.0.1 only. Every request for data needs the token that `swarm.py dashboard` prints in the address,
and every change goes through swarm.py, and only if the run offers that action at this moment.
"""

import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import socketserver
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import comm
import env
import swarm

HERE = Path(__file__).resolve().parent
WEB = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
       "/app.css": ("app.css", "text/css")}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
          "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
MAX_BODY = 64 * 1024
# How each action reaches swarm.py. Text goes over stdin, never on a command line.
ARGS = {
    "demo": ["demo", "--background", "--ask"], "solve": ["solve", "--background", "--ask", "-"],
    "approve": ["approve", "--background", "{topic}"], "change": ["change", "{topic}", "--background", "-"],
    "say": ["say", "{topic}", "-"], "apply": ["apply", "{topic}"], "discard": ["discard", "{topic}"],
    "cancel": ["cancel", "{topic}"], "answer": ["answer", "{topic}", "--background", "-"],
    "learn": ["learn", "{topic}"],
}


def info_path(root):
    """Where a running dashboard leaves its address: one per board, private to this user."""
    return env.state_dir() / f"dashboard-{hashlib.sha256(str(root).encode()).hexdigest()[:16]}.info"


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "swarm-dashboard"
    sys_version = ""
    timeout = 20  # a client that stops sending must not hold a thread for ever

    def log_message(self, *_):
        pass  # requests carry the board's text; keep it out of terminals and logs

    # --- plumbing ---

    def send(self, code, body, kind="application/json"):
        data = (json.dumps(body) if kind == "application/json" else body).encode()
        self.send_response(code)
        for name, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(data))),
                            ("Content-Security-Policy", POLICY), ("X-Content-Type-Options", "nosniff"),
                            ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                            ("Cache-Control", "no-store")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        """Refuse what did not come from our own page on this machine."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in hosts:
            self.send(403, {"error": "unknown host"})  # DNS rebinding arrives under a foreign name
            return False
        origin = self.headers.get("Origin")
        if origin and origin.removeprefix("http://") not in hosts:
            self.send(403, {"error": "foreign origin"})
            return False
        return True

    def authorized(self):
        if hmac.compare_digest(self.headers.get("X-Swarm-Token", "").encode("utf-8", "replace"),
                               self.server.token.encode()):
            return True
        self.send(401, {"error": "open the address that `swarm.py dashboard` printed"})
        return False

    # --- routes ---

    def do_GET(self):  # noqa: N802 (the name http.server calls)
        if not self.allowed():
            return
        if self.path in WEB:
            name, kind = WEB[self.path]
            return self.send(200, (HERE / "web" / name).read_text(encoding="utf-8"), kind)
        if not self.path.startswith("/api/"):
            return self.send(404, {"error": "not found"})
        if not self.authorized():
            return None
        try:
            if self.path == "/api/health":
                return self.send(200, {"ok": True, "version": swarm.VERSION})
            if self.path == "/api/runs":
                return self.send(200, self.server.runs())
            if self.path == "/api/topics":
                return self.send(200, {"topics": self.server.topics()})
            match = re.fullmatch(r"/api/topic/([^/]+)", self.path)
            if match and comm._match(comm.TOPIC_RE, unquote(match.group(1))):
                found = self.server.topic(unquote(match.group(1)))
                return self.send(200, found) if found else self.send(404, {"error": "no such topic"})
        except (comm.CommError, OSError) as exc:
            return self.send(500, {"error": str(exc)})
        return self.send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if not self.allowed() or not self.authorized():
            return None
        if self.path != "/api/action":
            return self.send(404, {"error": "not found"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if not self.headers.get("Content-Type", "").startswith("application/json") or not 0 < size <= MAX_BODY:
            return self.send(400, {"error": "send JSON"})
        try:
            ask = json.loads(self.rfile.read(size))
        except (ValueError, TimeoutError):
            self.close_connection = True
            return self.send(400, {"error": "send JSON"})
        code, answer = self.server.act(ask if isinstance(ask, dict) else {})
        return self.send(code, answer)


class Dashboard(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # The standard one also looks up this machine's name, which can take many seconds on macOS.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def __init__(self, cwd, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.cwd = Path(cwd).resolve()
        self.root = env.board_root(self.cwd)
        self.token = secrets.token_urlsafe(24)

    def runs(self):
        found = swarm.runs(self.root)[:50]
        return {"version": swarm.VERSION, "root": str(self.root), "repo": str(env.repo_top(self.cwd) or self.cwd),
                "start": swarm.START, "runs": [swarm.describe(s) for s in found]}

    def topics(self):
        return swarm.topics(self.root)

    def topic(self, name):
        tdir = self.root / name
        if not tdir.is_dir():
            return None
        key = comm.board_key(self.root)
        posts = [{k: m[k] for k in ("id", "ts", "from", "to", "type", "body")} for m in comm.messages(tdir)
                 if comm.trusted(key, m)]
        brief = tdir / swarm.BRIEF
        found = {"topic": name, "posts": posts[-300:], "brief": brief.read_text(encoding="utf-8").rstrip()
                 if brief.is_file() else None, "diff": None}
        if swarm._path(name).is_file():
            run = swarm.load(name, out=lambda _: None)
            found["brief"] = run.brief()
            if run.s["phase"] == "done" and Path(run.s["worktree"]).is_dir():
                found["diff"] = run.diff(binary=False)[:400_000]
        return found

    def act(self, ask):
        """Run one action through swarm.py, if the run offers it now: a page left open must not act on a stale view."""
        wanted, topic, text = ask.get("id"), ask.get("topic"), ask.get("input")
        if topic is None:
            offered = swarm.START
        else:
            if not isinstance(topic, str) or not comm._match(comm.TOPIC_RE, topic) or not swarm._path(topic).is_file():
                return 404, {"error": "no such solve"}
            state = swarm.load(topic).s
            offered = swarm.describe(state)["actions"]
        action = next((a for a in offered if a["id"] == wanted), None)
        if action is None or not action["enabled"] or wanted not in ARGS:
            return 409, {"error": f"{wanted!r} is not possible now; the page shows what is."}
        if action["input"] and not (isinstance(text, str) and text.strip()):
            return 400, {"error": action["input"]}
        argv = [a.replace("{topic}", topic or "") for a in ARGS[wanted]]
        r = subprocess.run([sys.executable, "-B", str(HERE / "swarm.py"), *argv, "--cwd", str(self.cwd)],
                           input=(text or "").strip() if action["input"] else "", capture_output=True, text=True,
                           timeout=60)
        out, err = r.stdout.strip(), r.stderr.strip().splitlines()
        if r.returncode != 0:
            return 422, {"error": (err[-1] if err else "it stopped without saying why").removeprefix("swarm: ")}
        return 200, {"ok": True, "out": out}


def make_server(cwd, port=0):
    return Dashboard(cwd, port)


def _alive(info):
    try:
        os.kill(info["pid"], 0)
    except (OSError, KeyError, TypeError):
        return False
    return True


def running(cwd):
    """The address of this board's dashboard, if one is up."""
    path = info_path(env.board_root(cwd))
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if _alive(info):
        return info
    path.unlink(missing_ok=True)
    return None


def serve(cwd, port, ready=print):
    for attempt in range(20):
        try:
            server = make_server(cwd, port + attempt if port else 0)
            break
        except OSError:
            if not port or attempt == 19:
                raise
    url = f"http://127.0.0.1:{server.server_address[1]}/#token={server.token}"
    path = info_path(server.root)
    # The address holds the token, so only this user may read it.
    fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "url": url, "root": str(server.root)}, f)
    ready(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        path.unlink(missing_ok=True)
