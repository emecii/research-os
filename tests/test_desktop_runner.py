"""The desktop protocol must never send a board key to the model or logs."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop_runner as desktop
from lab_access import issue
from server import make_server, tasks
from worker import BoardError

CONFIG = {
    "url": desktop.PILOT,
    "session": 1,
    "harness": "codex",
    "model": "test",
    "token": "ros_agent_" + "x" * 43,
}
COMMAND = [sys.executable, "-I", "-B", "-u", str(Path(desktop.__file__).resolve())]


def options(**overrides):
    return desktop.settings(json.dumps({**CONFIG, **overrides}).encode())[0]


class ProtocolTests(unittest.TestCase):
    def test_strict_permissions_and_origin(self):
        self.assertFalse(options().allow_autonomy)
        self.assertFalse(options().allow_experiments)
        self.assertTrue(
            options(autonomy=True, experiments=True, harness="claude").allow_autonomy
        )
        for change in [
            {"session": True},
            {"session": 0},
            {"model": "--other"},
            {"harness": "custom"},
            {"token": "ros_" + ("x" * 43)},
            {"url": "https://different.example"},
            {"url": desktop.PILOT + "@other.example"},
            {"url": "http://127.0.0.1:456/other"},
            {"experiments": 1},
            {"autonomy": True},
            {"autonomy": "false"},
            {"cmd": "whoami"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                options(**change)

    def test_invalid_message_keeps_key_off_output(self):
        result = subprocess.run(
            COMMAND,
            input=json.dumps(dict(CONFIG, model="--bad")),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout)["state"], "error")
        self.assertNotIn(CONFIG["token"], result.stdout)

    def test_key_must_match_before_poll(self):
        for change in [
            {"harness": "claude"},
            {"model": "different"},
            {"session_id": 8},
        ]:
            info = {
                "project": "lab",
                "role": "worker",
                "scope": {
                    "session_id": 1,
                    "harness": "codex",
                    "model": "test",
                    **change,
                },
            }
            events = []
            with patch.object(desktop.node, "_request", return_value=info) as api:
                desktop.monitor(
                    options(), lambda state, *_, events=events: events.append(state)
                )
                api.assert_called_once_with(desktop.PILOT, "session", None)
            self.assertEqual(events, ["denied"])

    def test_outage_reconnect_then_revocation(self):
        info = {
            "project": "lab",
            "role": "worker",
            "scope": {"session_id": 1, "harness": "codex", "model": "test"},
        }
        events = []
        with (
            patch.object(
                desktop.node,
                "_request",
                side_effect=[BoardError(503), info, {"job": None}, BoardError(401)],
            ) as api,
            patch.object(desktop.time, "sleep") as wait,
        ):
            desktop.monitor(
                options(), lambda state, *_, events=events: events.append(state)
            )
        self.assertEqual(events, ["reconnecting", "connected", "denied"])
        self.assertEqual(api.call_args_list[2].args[1:], ("sessions/1/poll", {}))
        self.assertGreater(wait.call_args_list[0].args[0], 1)

    def test_experiment_shutdown_releases_board_lease(self):
        info = {
            "project": "lab",
            "role": "worker",
            "scope": {"session_id": 1, "harness": "codex", "model": "test"},
        }
        with (
            patch.object(
                desktop.node,
                "_request",
                side_effect=[info, {"job": {"lease": "active"}}, {"ok": True}],
            ) as api,
            patch.object(
                desktop.session_runner, "experiment_turn", side_effect=KeyboardInterrupt
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            desktop.monitor(options(experiments=True), lambda *_: None)
        self.assertEqual(api.call_args.args[1], "sessions/1/experiment-finish")
        self.assertEqual(api.call_args.args[2]["lease"], "active")
        self.assertIn("error", api.call_args.args[2])

    def test_orphaned_worker_stops(self):
        with (
            patch.object(desktop.os, "getppid", return_value=1),
            patch.object(desktop.os, "kill") as kill,
        ):
            desktop._watch_parent(10)
        kill.assert_called_once_with(os.getpid(), desktop.signal.SIGTERM)


class DesktopIntegration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "lab.db"
        self.owner = issue(self.db, "lab", "Researcher", "lead")
        self.sid = self.api(
            "",
            {
                "title": "Private",
                "prompt": "test-message",
                "harness": "codex",
                "model": "test",
            },
        )["id"]
        self.token = self.api(f"/{self.sid}/key", {})["token"]
        self.server = make_server(0, self.db, True)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def api(self, path="", body=None):
        return tasks(
            self.db, "/api/sessions" + path, body, "Bearer " + self.owner, True
        )

    def exercise(self, wait):
        # Fake provider, real child executable, isolated import path, HTTP and SQLite.
        cli = self.root / "codex"
        pid = self.root / "pid"
        cli.write_text(f"""#!{sys.executable}
import json, os, pathlib, sys, time
assert "test-message" in sys.stdin.read()
assert not any(k.startswith("RESEARCH_OS_") for k in os.environ)
pathlib.Path({str(pid)!r}).write_text(str(os.getpid()))
if {wait!r}:time.sleep(30)
print(json.dumps(dict(type='item.completed',item=dict(id='one',type='agent_message',text='test-result'))))
""")
        cli.chmod(0o700)
        config = dict(
            CONFIG,
            url=f"http://127.0.0.1:{self.server.server_port}",
            session=self.sid,
            token=self.token,
        )
        proc = subprocess.Popen(
            COMMAND,
            cwd=self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PATH": str(self.root), "RESEARCH_OS_TOKEN": "stale"},
        )
        try:
            proc.stdin.write(json.dumps(config) + "\n")
            proc.stdin.close()
            proc.stdin = None
            end = time.monotonic() + 10
            while proc.poll() is None and time.monotonic() < end:
                if (
                    pid.exists()
                    and pid.stat().st_size
                    and (wait or self.api()["sessions"][0]["status"] == "idle")
                ):
                    break
                time.sleep(0.05)
            else:
                self.fail("Provider did not start or no answer reached the board")
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                out, err = proc.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(err, "")
        self.assertNotIn(self.token, out)
        self.assertNotIn("test-result", out)
        self.assertEqual(
            [json.loads(line)["state"] for line in out.splitlines()],
            ["starting", "connected", "stopped"],
        )
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)
        return self.api()["sessions"][0]

    def test_real_child_uses_scoped_key(self):
        row = self.exercise(False)
        self.assertEqual(row["messages"][-1]["text"], "test-result")

    def test_terminate_during_turn_reaps_provider_and_releases_lease(self):
        row = self.exercise(True)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(len(row["messages"]), 1)
