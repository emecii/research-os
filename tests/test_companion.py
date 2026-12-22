import io
import json
import os
import plistlib
import secrets
import subprocess
import sys
import threading
import time
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

import companion
import node
import pairing
from worker import BoardError


class CompanionTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.app = self.home / "agent.pyz"
        with ZipFile(self.app, "w") as archive:
            archive.writestr("__main__.py", "")
        self.args = SimpleNamespace(
            companion="install",
            session=8,
            url="https://lab.test",
            harness="codex",
            model="demo",
            allow_external=True,
            doctor=False,
            allow_experiments=False,
            allow_autonomy=False,
            timeout=60,
            poll_interval=3,
            watch_seconds=3600,
            limit=8,
        )
        self.scope = {"session_id": 8, "model": "demo", "harness": "codex"}
        self.token = "synthetic-session-key"
        self.keychain = self.mock("companion._keychain")
        self.launch = self.mock("companion._launch")
        self.launch.side_effect = lambda cmd, *args: cmd != "print"
        self.request = self.mock(
            "node._request", return_value={"project": "lab", "scope": self.scope}
        )
        self.mock("companion.shutil.which", return_value="/bin/codex")
        self.mock("companion.sys.platform", "darwin")
        self.mock("companion.sys.argv", [str(self.app)])
        self.mock("companion.Path.home", return_value=self.home)

    def mock(self, *args, **kwargs):
        p = patch(*args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def invoke(self, command):
        self.args.companion = command
        output = io.StringIO()
        with redirect_stdout(output):
            companion.main(self.args, self.token if command == "install" else None)
        return output.getvalue()

    def test_install_status_and_uninstall(self):
        with patch.dict(os.environ, {"RESEARCH_OS_TOKEN": self.token}):
            self.invoke("install")
        label = companion._label(self.args)
        self.keychain.assert_called_once_with(label, "put", self.token)
        plist = next(self.home.rglob("*.plist"))
        definition = plistlib.loads(plist.read_bytes())
        self.assertTrue(definition["RunAtLoad"])
        self.assertFalse(definition["KeepAlive"]["SuccessfulExit"])
        self.assertNotIn("--allow-experiments", definition["ProgramArguments"])
        self.assertNotIn("--prompt-token", definition["ProgramArguments"])
        self.assertEqual(definition["Label"], label)
        for f in self.home.rglob("*"):
            if f.is_file() and f != self.app:
                self.assertEqual(f.stat().st_mode & 0o077, 0)
                self.assertNotIn(self.token.encode(), f.read_bytes())
        self.launch.side_effect = lambda *a: True
        self.assertEqual(json.loads(self.invoke("status"))["state"], "starting")
        self.invoke("uninstall")
        self.keychain.assert_called_with(label, "delete")
        self.assertFalse(plist.exists())
        self.assertFalse(list(self.home.rglob("status.json")))
        self.assertEqual(json.loads(self.invoke("status"))["state"], "absent")

    def test_experiments_require_explicit_permission(self):
        self.args.allow_experiments = True
        self.invoke("install")
        plist = next(self.home.rglob("*.plist"))
        self.assertIn(
            "--allow-experiments",
            plistlib.loads(plist.read_bytes())["ProgramArguments"],
        )

        self.assertNotIn(
            "--allow-autonomy",
            plistlib.loads(plist.read_bytes())["ProgramArguments"],
        )

    def test_companion_persists_explicit_autonomy_consent(self):
        self.args.allow_experiments = True
        self.args.allow_autonomy = True
        self.invoke("install")
        plist = next(self.home.rglob("*.plist"))
        argv = plistlib.loads(plist.read_bytes())["ProgramArguments"]
        self.assertIn("--allow-experiments", argv)
        self.assertIn("--allow-autonomy", argv)

    def test_no_persistence_for_wrong_scope_or_unscoped_login(self):
        for scope in (
            {},
            {**self.scope, "model": "other"},
            {**self.scope, "session_id": 32},
        ):
            self.request.return_value = {"scope": scope}
            with self.assertRaises(node.NodeError):
                self.invoke("install")
        self.keychain.assert_not_called()
        self.launch.assert_not_called()
        self.assertIsNone(node._prompted_token.get())

    def test_failed_bootstrap_rolls_back(self):
        self.launch.side_effect = lambda *a: False
        with self.assertRaises(node.NodeError):
            self.invoke("install")
        self.keychain.assert_called_with(companion._label(self.args), "delete")
        self.assertFalse(list(self.home.rglob("*.plist")))

    def test_network_outage_backs_off_resets_then_stops_on_revocation(self):
        sleep = self.mock("companion.time.sleep")
        self.mock("companion.random.uniform", return_value=1)
        info = self.request.return_value
        self.request.side_effect = [
            TimeoutError(),
            BoardError(503),
            info,
            {"job": None},
            BoardError(429),
            BoardError(401),
        ]
        events = []
        companion._monitor(self.args, events.append)
        self.assertEqual(
            events,
            [
                "reconnecting",
                "reconnecting",
                "connected",
                "reconnecting",
                "key expired or revoked",
            ],
        )
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4, 3, 2])

    def test_direct_run_cannot_elevate_experiment_permission(self):
        self.invoke("install")
        definition = plistlib.loads(next(self.home.rglob("*.plist")).read_bytes())
        self.mock(
            "companion.sys.argv",
            [*definition["ProgramArguments"][2:], "--allow-experiments"],
        )
        self.args.allow_experiments = True
        with self.assertRaisesRegex(node.NodeError, "permissions"):
            self.invoke("run")
        self.keychain.assert_called_once()


class MacIntegration(TestCase):
    @skipUnless(
        sys.platform == "darwin" and os.getenv("ROS_TEST_LAUNCHD") == "1",
        "Opt in on macOS with ROS_TEST_LAUNCHD=1 and Codex installed",
    )
    def test_launchd_recovers_and_uninstalls(self):
        """Temporary login item + Keychain entry. No provider calls or real board."""
        token = secrets.token_urlsafe()
        sid = secrets.randbelow(1_000_000_000) + 1
        polls = []

        class Board(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def expected(self, path):
                if (
                    self.path == path
                    and self.headers.get("Authorization") == "Bearer " + token
                ):
                    return True
                self.send_error(401)
                return False

            def do_GET(self):
                if self.expected("/api/session"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(
                        json.dumps(
                            {
                                "project": "lab",
                                "scope": {
                                    "session_id": sid,
                                    "harness": "codex",
                                    "model": "test",
                                },
                            }
                        ).encode()
                    )

            def do_POST(self):
                if self.expected(f"/api/sessions/{sid}/poll"):
                    self.send_response(503 if not polls else 200)
                    self.end_headers()
                    self.wfile.write(b'{"job":null}')
                    polls.append(time.monotonic())

        with TemporaryDirectory() as d, HTTPServer(("127.0.0.1", 0), Board) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            app = Path(d, "agent.pyz")
            app.write_bytes(pairing.runner())

            def invoke(mode):
                cmd = [
                    sys.executable,
                    "-I",
                    str(app),
                    "--session",
                    str(sid),
                    "--url",
                    f"http://127.0.0.1:{server.server_port}",
                    "--companion",
                    mode,
                ]
                env = os.environ.copy()
                if mode == "install":
                    cmd += ["--harness", "codex", "--model", "test", "--allow-external"]
                    env["RESEARCH_OS_TOKEN"] = token
                return subprocess.check_output(cmd, env=env, text=True, timeout=40)

            try:
                invoke("install")
                for _ in range(16):
                    time.sleep(1)
                    if (
                        len(polls) >= 2
                        and json.loads(invoke("status"))["state"] == "connected"
                    ):
                        break
                else:
                    self.fail("Login agent did not recover from initial 503")
                self.assertGreater(polls[1] - polls[0], 1)
            finally:
                server.shutdown()
                invoke("uninstall")
                status = json.loads(invoke("status"))
                self.assertFalse(status["installed"] or status["loaded"])
