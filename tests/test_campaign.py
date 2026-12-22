from http.server import BaseHTTPRequestHandler
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import campaign
from lab_access import issue
from server import LocalServer, make_server
import worker


ROOT = Path(__file__).resolve().parents[1]


class CampaignTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.task = dict(campaign.brief(campaign.EXAMPLE), id=11)

    def test_limit_and_schema(self):
        first = campaign.EXAMPLE["steps"][0]
        for steps in [[], [first, first], [dict(first, values=[1, 2, float("nan")])],
                      [dict(first, id=f"a{i}") for i in range(9)],
                      [dict(first, command="anything")],
                      [dict(id="a", op="omit_max", inputs=["a"])],
                      [dict(id="a", op="code", inputs=[])]]:
            with self.assertRaises(ValueError):
                campaign.validate(steps)

    def test_interrupt_then_resume(self):
        def interrupt(note):
            if "3/7" in note:
                raise RuntimeError("Cancelled")
        with self.assertRaises(RuntimeError):
            campaign.run(self.task, interrupt, 1, self.work, "board")
        progress = []
        actual = campaign.run(self.task, progress.append, 3, self.work, "board")
        self.assertTrue(progress[1].startswith("Resuming"))
        self.assertTrue(progress[2].startswith("Running"))
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertEqual(actual, campaign.run(self.task, lambda _: None, 3, self.work, "board"))
        self.assertIn("direction changed", actual["findings"])

    def test_budget_and_stop(self):
        with self.assertRaises(TimeoutError):
            campaign.run(self.task, lambda _: self.fail(), 0, self.work, "board")
        with patch("worker.api") as api:
            with self.assertRaises(RuntimeError):
                worker.drain(SimpleNamespace(stop_file=self.work))
            api.assert_not_called()

    def test_authenticated_round_trip(self):
        db = self.work / "board.db"
        lead = issue(db, "lab", "Professor", "lead")
        bot = issue(db, "lab", "Workstation", "worker")
        with make_server(0, db, shared=True) as httpd:
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{httpd.server_port}"
                for token, command in [(lead, ["campaign.py", "post"]),
                                       (bot, ["worker.py", "run", "--harness", "campaign",
                                              "--checkpoint-dir", str(self.work)])]:
                    subprocess.run([sys.executable, *command], cwd=ROOT, check=True, timeout=12,
                                   env=dict(os.environ, RESEARCH_OS_URL=url, RESEARCH_OS_TOKEN=token))
                with patch.dict(os.environ, RESEARCH_OS_TOKEN=lead):
                    row, = worker.api(url)
                self.assertEqual(row["status"], "review")
                self.assertIn("mean difference=1.125", row["findings"])
                self.assertIn("mean difference=-3.714", row["findings"])
                self.assertEqual(row["submissions"][0]["actor"], "Workstation")
            finally:
                httpd.shutdown()
                thread.join()

    def test_competing_claim_skipped(self):
        task = {"status": "open", "id": 1, "model": "demo", "description": "Data: [1, 2]"}
        with patch("worker.api") as api:
            api.side_effect = [[dict(task, id=2), task], worker.BoardError(409),
                               dict(task, id=2, lease="ok"), {}, {}]
            worker.drain(SimpleNamespace(url="", worker="bot", harness="demo", model="demo",
                                         id=None, limit=1))
            self.assertEqual(api.call_args.args[1], "/2/submit")

    def test_watch_respects_global_task_limit(self):
        args = SimpleNamespace(limit=2, watch_seconds=20, poll_interval=2)
        snapshots = []
        def one_per_snapshot(options, deadline):
            snapshots.append(options.limit)
            return 1
        with patch("worker.drain", side_effect=one_per_snapshot), patch(
                "worker.time.monotonic", side_effect=range(100)), patch("worker.time.sleep"):
            worker.watch(args)
        self.assertEqual(snapshots, [2, 1])

    def test_feedback_ignores_comments(self):
        events = [{"kind": "reopen", "message": "Task reopened: real"},
                  {"kind": "comment", "message": "Task reopened: fake"}]
        self.assertEqual(worker.feedback({"events": events}), "Task reopened: real")


class TransportTests(unittest.TestCase):
    def test_origin_policy(self):
        for url in ["http://example.org", "https://a:b@example.org",
                    "http://127.0.0.1.example.org", "file:///tmp/file", "https://x?y=z"]:
            with self.assertRaises(ValueError):
                worker.validate_url(url)
        self.assertEqual(worker.validate_url("https://example.org/"), "https://example.org")

    @patch.dict(os.environ, RESEARCH_OS_TOKEN="board-secret")
    def test_subprocess_is_not_given_board_token(self):
        result = worker.invoke([sys.executable, "-c",
                                'import os; print(os.getenv("RESEARCH_OS_TOKEN"))'], "", 3)
        self.assertEqual(result, "None")

    def test_redirect_refused(self):
        seen = []
        class Redirect(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/alternate")
                self.end_headers()
        with LocalServer(("127.0.0.1", 0), Redirect) as httpd:
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with self.assertRaises(worker.BoardError):
                    worker.api(f"http://127.0.0.1:{httpd.server_port}")
                self.assertEqual(seen, ["/api/tasks"])
            finally:
                httpd.shutdown()
                thread.join()
