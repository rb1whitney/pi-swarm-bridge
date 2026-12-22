"""The web dashboard: one page for every harness, and agy's only view. It must be safe to leave running."""

import http.client
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import dashboard
from fakes import Sandbox, env


class DashboardTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.server = dashboard.make_server(self.repo, port=0)
        self.port, self.token = self.server.server_address[1], self.server.token
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, token=True, host=None, origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if token:
            headers["X-Swarm-Token"] = self.token
        if origin:
            headers["Origin"] = origin
        if body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body)
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        data = r.read().decode()
        conn.close()
        is_json = r.getheader("Content-Type", "").startswith("application/json")
        return r.status, (json.loads(data) if is_json else data), r

    def raw(self, *lines, body=b""):
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall("\r\n".join([*lines, f"Host: 127.0.0.1:{self.port}", "", ""]).encode("latin-1") + body)
            return b"".join(iter(lambda: s.recv(4096), b"")).decode("latin-1").split("\r\n")[0]

    def test_malformed_requests_get_an_answer(self):
        post = ("POST /api/action HTTP/1.1", f"X-Swarm-Token: {self.token}", "Content-Type: application/json")
        self.assertIn(" 400 ", self.raw(*post, "Content-Length: abc"))
        self.assertIn(" 401 ", self.raw("GET /api/runs HTTP/1.1", "X-Swarm-Token: \xff\xe9"))

    def test_a_body_that_never_arrives_does_not_hold_the_server(self):
        with mock.patch.object(dashboard.Handler, "timeout", 0.3):
            self.assertIn(" 400 ", self.raw("POST /api/action HTTP/1.1", f"X-Swarm-Token: {self.token}",
                                            "Content-Type: application/json", "Content-Length: 500", body=b"{}"))

    def test_starting_does_not_look_up_this_machines_name(self):
        with mock.patch("socket.getfqdn", side_effect=AssertionError("slow on macOS")):
            dashboard.make_server(self.repo, port=0).server_close()

    def test_listens_on_this_machine_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_the_page_loads_without_secrets_and_with_a_strict_policy(self):
        code, page, r = self.call("GET", "/", token=False)
        self.assertEqual(code, 200)
        self.assertNotIn(self.token, page)
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        for asset in ("/app.js", "/app.css"):
            self.assertEqual(self.call("GET", asset, token=False)[0], 200)

    def test_data_needs_the_token(self):
        self.assertEqual(self.call("GET", "/api/runs", token=False)[0], 401)
        self.assertEqual(self.call("GET", "/api/runs")[0], 200)

    def test_a_page_from_another_site_cannot_reach_it(self):
        # DNS rebinding arrives with a foreign Host; a cross-site form or fetch with a foreign Origin.
        self.assertEqual(self.call("GET", "/api/runs", host="evil.example:80")[0], 403)
        self.assertEqual(self.call("POST", "/api/action", {"id": "demo"}, origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("GET", "/../../etc/passwd")[0], 404)

    def test_runs_and_topics_come_from_the_core(self):
        self.plan("--check", "true")
        code, data, _ = self.call("GET", "/api/runs")
        self.assertEqual(code, 200)
        self.assertEqual(data["runs"][0]["topic"], "t1")
        self.assertEqual([a["id"] for a in data["runs"][0]["actions"]], ["approve", "change", "discard"])
        topics = self.call("GET", "/api/topics")[1]["topics"]
        self.assertEqual([(t["topic"], t["is_run"]) for t in topics], [("t1", True)])
        detail = self.call("GET", "/api/topic/t1")[1]
        self.assertEqual(detail["brief"], "it is broken")
        self.assertEqual(detail["posts"][0]["type"], "brief")
        self.assertEqual(self.call("GET", "/api/topic/..")[0], 404)

    def test_an_action_runs_only_while_the_run_offers_it(self):
        self.plan("--check", "true")
        self.assertEqual(self.call("POST", "/api/action", {"topic": "t1", "id": "apply"})[0], 409)
        code, data, _ = self.call("POST", "/api/action", {"topic": "t1", "id": "change", "input": "keep the name"})
        self.assertEqual(code, 200, data)
        self.assertIn("topic=t1", data["out"])
        for _ in range(100):
            if not self.status()["is_running"]:
                break
            time.sleep(0.1)
        user = [m for m in self.board() if m["from"] == "human"]
        self.assertEqual(user[-1]["body"], "keep the name")

    def test_text_actions_need_text_and_unknown_ones_are_refused(self):
        self.plan("--check", "true")
        self.assertEqual(self.call("POST", "/api/action", {"topic": "t1", "id": "change"})[0], 400)
        self.assertEqual(self.call("POST", "/api/action", {"topic": "t1", "id": "rm"})[0], 409)
        self.assertEqual(self.call("POST", "/api/action", {"topic": "nope", "id": "discard"})[0], 404)

    def test_a_demo_can_be_started_from_an_empty_page(self):
        with mock.patch.dict(os.environ, {"TMPDIR": str(self.base)}):
            code, data, _ = self.call("POST", "/api/action", {"id": "demo"})
        self.assertEqual(code, 200, data)
        self.assertIn("topic=", data["out"])
        topic = re.search(r"topic=(\S+)", data["out"])[1]
        self.assertEqual(self.status(topic)["phase"], "asking")
        self.assertEqual(self.call("POST", "/api/action", {"topic": topic, "id": "answer", "input": "1"})[0], 200)
        # The demo works on in the background; its files cannot be cleaned up while it still writes them.
        deadline = time.monotonic() + 60
        while self.status(topic)["is_running"] and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(self.status(topic)["phase"], "planned")


class BackgroundTest(Sandbox):
    def test_opening_the_browser_does_not_hold_the_callers_output_open(self):
        # A browser started as our child kept agy's command runner waiting for output that never ended.
        browser = self.base / "browser.sh"
        browser.write_text("#!/bin/sh\nsleep 20\n")
        browser.chmod(0o755)
        envs = {**os.environ, "BROWSER": str(browser)}
        start = time.monotonic()
        script = str(Path(dashboard.__file__).with_name("swarm.py"))
        argv = [sys.executable, "-B", script, "dashboard", "--background", "--open", "--cwd", str(self.repo)]
        r = subprocess.run(argv, capture_output=True, text=True, env=envs, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.monotonic() - start, 10)
        self.swarm("dashboard", "--stop")

    def test_one_dashboard_per_repository_found_again_and_stopped(self):
        code, out, _ = self.swarm("dashboard", "--background")
        self.assertEqual(code, 0, out)
        url = out.strip().splitlines()[-1]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/#token=[\w-]+$")
        self.assertEqual(self.swarm("dashboard", "--background")[1].strip().splitlines()[-1], url)
        self.assertEqual(self.swarm("dashboard", "--stop")[0], 0)
        self.assertFalse(list(env.state_dir().glob("dashboard-*")))
