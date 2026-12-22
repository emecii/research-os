import io
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import node
from lab_access import issue
from server import make_server, tasks


class NodeControls(unittest.TestCase):
    def cli(self, *args):
        with (
            patch.object(sys, "argv", ["node.py", *args]),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch.object(node, "serve", side_effect=AssertionError("unexpected worker")),
        ):
            node.main()
            return output.getvalue()

    def test_scoped_key_controls_via_http(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "lab.db"
            lead = issue(db, "pilot", "Professor", "lead")
            worker = tasks(
                db,
                "/api/agent-keys",
                dict(name="Agent", model="demo", harness="codex", stages=["plan"]),
                "Bearer " + lead,
                True,
            )["token"]
            with make_server(0, db, True) as board:
                threading.Thread(target=board.serve_forever, daemon=True).start()
                try:
                    with patch.dict(os.environ, {
                        "RESEARCH_OS_URL": f"http://127.0.0.1:{board.server_port}",
                        "RESEARCH_OS_TOKEN": worker,
                    }):
                        self.assertIn("limit none", self.cli("--contribution-status"))
                        self.assertIn("limit 3", self.cli("--daily-limit", "3"))
                        self.assertIn("paused", self.cli("--pause"))
                        self.assertIn("limit 3", self.cli("--contribution-status"))
                        self.assertIn("paused", self.cli("--daily-limit", "none"))
                        self.assertIn("limit none", self.cli("--resume"))
                        self.assertIn("enabled", self.cli("--contribution-status"))
                finally:
                    board.shutdown()
            self.assertEqual(tasks(db, "/api/workers", None, "Bearer " + lead, True), [])

    def test_invalid_command_does_not_contact_board_or_prompt(self):
        with (
            patch("sys.stderr", new_callable=io.StringIO),
            patch.object(node, "_request") as request,
            patch.object(node.getpass, "getpass") as prompt,
        ):
            for flags in (
                ["--daily-limit", "0"],
                ["--daily-limit", "10001"],
                ["--daily-limit", "invalid"],
                ["--pause", "--resume"],
                ["--resume", "--doctor"],
                ["--pause", "--session", "4"],
                ["--contribution-status", "--daily-limit", "1"],
                ["--pause", "--url", "http://lab.example.org", "--prompt-token"],
            ):
                with self.subTest(flags=flags), self.assertRaises(SystemExit):
                    self.cli(*flags)
            request.assert_not_called()
            prompt.assert_not_called()

    def test_malformed_policy_does_not_update_or_echo(self):
        with (
            patch.object(node, "_request", return_value={"day": "sensitive"}),
            patch.object(node, "post") as post,
            patch("sys.stderr", new_callable=io.StringIO) as err,
            self.assertRaises(SystemExit),
        ):
            self.cli("--pause")
        post.assert_not_called()
        self.assertNotIn("sensitive", err.getvalue())

    def test_status_read_only(self):
        data = dict(paused=False, daily_limit=4, used=4, day="2026-12-22")
        with patch.object(node, "_request", return_value=data) as request:
            self.assertIn("daily limit reached", self.cli("--contribution-status"))
            request.assert_called_once_with(node.board_url(), "workers/policy")
