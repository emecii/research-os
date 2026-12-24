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
