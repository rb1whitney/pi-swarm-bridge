"""The optional Omnigent backend, against a fake local server."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from fakes import agents, comm


class OmnigentTest(unittest.TestCase):
    def setUp(self):
        self.items, self.posted = [], []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply({"data": test.items[::-1]} if "/items" in self.path else {"status": "idle"})

            def do_POST(self):
                test.posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                test.say("second answer")
                self.reply({})

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.member = {"name": "claude-lead", "kind": "claude", "model": "haiku"}

    def say(self, text):
        self.items.append({"id": str(len(self.items)), "type": "message", "role": "assistant",
                           "content": [{"type": "output_text", "text": text}]})

    def test_creates_a_session_then_wakes_the_same_one(self):
        backend, sid = agents.OmnigentBackend(self.url, poll=0.01), "a" * 32

        def create(cmd, cwd, timeout, stdin=None):
            self.say("first answer")
            return 0, json.dumps({"id": sid}), ""

        with mock.patch.object(agents, "run", side_effect=create) as run:
            self.assertEqual(backend.turn(self.member, "one", ".", False), "first answer")
            self.assertEqual(backend.turn(self.member, "two", ".", False), "second answer")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.posted[0]["data"]["content"][0]["text"], "two")
        self.assertEqual(backend.sessions, {"claude-lead": sid})

    def test_agy_and_codex_run_as_a_direct_command(self):
        backend = agents.OmnigentBackend(self.url, direct=agents.CliBackend())
        for kind in ("agy", "codex"):
            with mock.patch.object(agents, "run", return_value=(0, "PASS", "")) as run:
                answer = backend.turn({"name": f"{kind}-reviewer", "kind": kind, "model": "m"}, "x", ".", False)
            self.assertEqual((answer, run.call_args.args[0][0], backend.sessions), ("PASS", kind, {}))

    def test_silence_says_where_to_look(self):
        backend = agents.OmnigentBackend(self.url, {"claude-lead": "b" * 32}, poll=0.01)
        with mock.patch.object(agents, "TURN_SECONDS", 0):
            with self.assertRaisesRegex(comm.CommError, "waiting for you.*/c/b"):
                backend.turn(self.member, "x", ".", False)

    def test_only_local_servers(self):
        for url in ("https://example.com", "http://10.0.0.1:6767", "file:///etc/passwd"):
            with self.assertRaises(comm.CommError):
                agents.OmnigentBackend(url)


if __name__ == "__main__":
    unittest.main()
