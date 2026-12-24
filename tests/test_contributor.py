"""Real two-account contributor client and local execution guardrails."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import contributor
from lab_access import issue
from server import make_server


class ContributorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        db = self.home / "lab.db"
        self.server = make_server(0, db, shared=True)
        self.lead = issue(db, "pilot", "Owner", "lead")
        self.worker = issue(db, "pilot", "Analyst", "researcher")
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval":0.05}, daemon=True).start()
        self.key = str(uuid4())

    def call(self, token, op, payload=None, status=0):
        req = dict(origin=self.origin, token=token, op=op, payload=payload)
        if op not in ("list", "create"):
            req["id"] = self.key
        reply = subprocess.run([sys.executable, "-I", "-B", contributor.__file__, "--json"],
                               input=json.dumps(req), capture_output=True, text=True, timeout=10)
        self.assertNotIn(token, reply.stdout + reply.stderr)
        self.assertEqual(reply.returncode, int(bool(status)), reply.stdout)
        body = json.loads(reply.stdout)
        if status:
            self.assertEqual(body["status"], status)
        return body

    def create(self):
        return self.call(self.lead, "create", dict(id=self.key, title="Test", description="Review a finding",
                         criteria=["Show calculation"], provider="claude", context="3 of 4 cases"))

    def test_roundtrip(self):
        self.create()
        self.assertEqual(self.call(self.worker, "list")["tasks"][0]["id"], self.key)
        self.assertEqual(self.call(self.worker, "show")["status"], "open")
        self.call(self.worker, "claim", {"provider":"codex"}, status=409)
        row = self.call(self.worker, "claim", {"provider":"claude"})
        self.call(self.worker, "progress", {"message":"Reviewing", "revision":row["revision"]})
        self.assertEqual(self.call(self.worker,"pause")["status"], "paused")
        self.assertEqual(self.call(self.worker,"resume")["status"], "running")
        data = {"findings":"75%", "evidence":"3/4", "artifacts":["https://example.org/report"]}
        self.call(self.worker, "submit", data)
        revised = self.call(self.lead, "changes", {"message":"Explain precision"})
        self.assertIn("Explain precision", contributor.brief(revised))
        self.call(self.worker, "submit", dict(data, evidence="Exact 3 of 4"))
        self.assertEqual(self.call(self.lead,"accept")["status"], "accepted")
        self.call("invalid-token", "list", status=401)

    def test_interactive_reviews_do_not_automatically_submit(self):
        self.create()
        answers = ["1","claim","y","1","run","y","1","submit","y","source","","n","q"]
        with patch("sys.stdin.isatty", return_value=True), patch("getpass.getpass",return_value=self.worker), \
                patch("builtins.input",side_effect=answers), patch("builtins.print"), \
                patch("contributor.local_answer",return_value="Draft analysis") as turn:
            contributor.interactive(self.origin)
        provider, prompt, deadline = turn.call_args.args
        self.assertEqual(provider, "claude")
        self.assertIn("3 of 4 cases", prompt)
        self.assertNotIn(self.worker,prompt)
        self.assertGreater(deadline, time.monotonic())
        self.assertEqual(self.call(self.lead, "show")["submissions"], [])

    def test_one_agent_task_only_and_no_personal_data(self):
        personal = self.create()
        template = dict(title="Agent task", description="Check the arithmetic", context="7/12, 9/12",
                        target="agent", budget=1, provider="any", criteria=["State the difference"])
        other = dict(template, id=str(uuid4()), provider="copilot")
        self.call(self.lead, "create", other)
        mine = dict(template, id=str(uuid4()))
        self.call(self.worker, "create", mine)
        first, second = str(uuid4()), str(uuid4())
        self.call(self.lead, "create", dict(tasks=[dict(template, id=first), dict(template, id=second)]))
        with patch("contributor.shutil.which", return_value="/test/claude"), \
                patch("contributor.local_answer", return_value="Two steps fewer.") as turn:
            start = time.monotonic()
            result = contributor.agent_once(self.origin, self.worker, "claude", 5)
            self.assertEqual((result["status"], result["id"]), ("review", first))
            self.assertIn("Automated claude", result["evidence"])
            self.assertEqual(turn.call_count, 1)
            provider, prompt, deadline = turn.call_args.args
            self.assertEqual(provider, "claude")
            self.assertLess(deadline, start+61)
            self.assertIn("7/12", prompt)
            self.assertNotIn(personal["context"], prompt)
            self.assertNotIn(self.worker, prompt)
            for row in (mine, other, personal):
                self.assertIsNone(contributor.agent_once(self.origin, self.worker, "claude", 1, row["id"]))
            self.assertEqual(turn.call_count, 1)
            self.assertEqual(contributor.request(self.origin, self.lead, "show", second)["status"], "open")
            self.assertEqual(contributor.request(self.origin, self.lead, "accept", first)["status"], "accepted")

    def test_agent_command_with_protected_input_and_isolated_provider(self):
        self.call(self.lead, "create", dict(id=self.key, target="agent", title="Review",
                  description="Check three of four", criteria=["Explain"], provider="claude"))
        binary = self.home / "claude"
        binary.write_text("""#!/usr/bin/env python3
import json, os, sys
assert "RESEARCH_OS_TOKEN" not in os.environ
assert "Check three of four" in sys.stdin.read()
assert sys.argv[sys.argv.index("--tools")+1] == ""
assert "--strict-mcp-config" in sys.argv and "--safe-mode" in sys.argv
assert os.path.basename(os.getcwd()).startswith("research-task-")
print(json.dumps(dict(result="3 / 4 = 75%", subtype="success",
                      session_id=sys.argv[sys.argv.index("--session-id")+1])))
""")
        binary.chmod(0o700)
        env = dict(os.environ, PATH=str(self.home)+os.pathsep+os.environ["PATH"],
                   RESEARCH_OS_TOKEN="guard")
        args = [sys.executable, "-I", "-B", contributor.__file__, "--origin", self.origin, "agent",
                "--provider", "claude", "--minutes", "1", "--task", self.key, "--token-stdin"]
        reply = subprocess.run(args, env=env, text=True, input=self.worker, capture_output=True, timeout=15)
        self.assertNotIn(self.worker, reply.stdout + reply.stderr)
        self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertNotIn("75%", reply.stdout)
        answer = self.call(self.lead, "show")
        self.assertEqual((answer["status"], answer["findings"]), ("review", "3 / 4 = 75%"))
        self.assertEqual(self.call(self.lead, "accept")["status"], "accepted")

    def test_agent_failure_releases_before_submission_and_stale_run_cannot_publish(self):
        self.call(self.lead, "create", dict(id=self.key, target="agent", title="Review",
                  description="Check the counts", criteria=["Recount"], provider="claude"))
        def cancel(*args):
            self.call(self.lead, "cancel")
            return "Answer after cancellation"
        with patch("contributor.shutil.which", return_value="/test/claude"), \
                patch("contributor.local_answer", side_effect=contributor.ClientError("stopped")) as turn:
            for minutes in (0, 6):
                with self.assertRaises(contributor.ClientError):
                    contributor.agent_once(self.origin, self.worker, "claude", minutes)
            turn.assert_not_called()
            with self.assertRaisesRegex(contributor.ClientError, "stopped"):
                contributor.agent_once(self.origin, self.worker, "claude", 1)
            self.assertEqual(self.call(self.lead, "show")["status"], "open")
            turn.side_effect = cancel
            with self.assertRaises(contributor.ClientError):
                contributor.agent_once(self.origin, self.worker, "claude", 1)
            last = self.call(self.lead, "show")
            self.assertEqual(last["status"], "cancelled")
            self.assertEqual(last["submissions"], [])

    def test_run_budget_and_origin_boundaries(self):
        for url in ("http://example.org", "https://host/path", "https://x@host", "https://x#fragment",
                    "https://x?param=y", "https://x\\z", "http://127.0.0.1:43@remote"):
            with self.assertRaises(contributor.ClientError):
                contributor.validate_origin(url)
        with patch("contributor.shutil.which",return_value="claude"), patch("subprocess.Popen") as proc:
            with self.assertRaisesRegex(contributor.ClientError, "exhausted"):
                contributor.local_answer("claude", "Check", time.monotonic()-1)
            proc.assert_not_called()
        with patch.dict(os.environ, RESEARCH_OS_TOKEN="lab-secret"), \
                patch("contributor.shutil.which",return_value="claude"), patch("subprocess.Popen") as proc:
            child = proc.return_value.__enter__.return_value
            child.communicate.side_effect = subprocess.TimeoutExpired("adapter",1)
            with self.assertRaisesRegex(contributor.ClientError, "stopped"):
                contributor.local_answer("claude", "Check", time.monotonic()+5)
            child.terminate.assert_called_once()
            self.assertLessEqual(child.communicate.call_args.kwargs["timeout"],5)
            self.assertNotIn("RESEARCH_OS_TOKEN",proc.call_args.kwargs["env"])
