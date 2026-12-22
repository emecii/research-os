import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from lab_access import Problem, issue, revoke
from server import tasks, make_server


class Pairing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "lab.db"
        self.lead = issue(self.db, "pilot", "Professor", "lead")
        self.other = issue(self.db, "other", "Other", "lead")
        self.reg = dict(
            name="Assistant",
            harness="codex",
            model="demo-model",
            stages=["plan", "execute"],
        )
        self.key = self.call("agent-keys", self.reg)
        self.token = self.key["token"]

    def call(self, route, data=None, token=None):
        return tasks(
            self.db,
            "/api/" + route,
            data,
            authorization="Bearer " + (token or self.lead),
            shared=True,
        )

    def denied(self, route, data=None, token=None, status=403):
        with self.assertRaises(Problem) as ctx:
            self.call(route, data, token or self.token)
        self.assertEqual(ctx.exception.status, status)

    def test_rotation_preserves_private_workspace_and_invalidates_keys(self):
        from lab_access import rotate_member

        session = self.call(
            "sessions", dict(title="Private", model="demo-model", harness="codex")
        )
        runner = self.call(f"sessions/{session['id']}/key", {})["token"]
        replacement = rotate_member(self.db, session["owner"])
        for old in (runner, self.lead, self.token):
            self.denied("session", token=old, status=401)
        self.assertEqual(
            self.call("sessions", token=replacement)["sessions"][0]["title"], "Private"
        )

    def test_desktop_attach_and_cancel_are_scoped(self):
        session = self.call(
            "sessions", dict(title="Local", harness="codex", model="demo")
        )
        path = f"sessions/{session['id']}/"
        first = self.call(path + "key", {"if_idle": True})
        other = self.call(path + "key", {})
        self.assertFalse(
            self.call(path + "disconnect", {"key_id": first["id"]})["revoked"]
        )
        self.call(path + "poll", {}, other["token"])
        self.denied(path + "key", {"if_idle": True}, self.lead, status=409)
        self.call(path + "poll", {}, other["token"])
        self.assertTrue(
            self.call(path + "disconnect", {"key_id": other["id"]})["revoked"]
        )
        self.denied("session", token=other["token"], status=401)
        self.denied(path + "key", {"if_idle": 1}, self.lead)

    def test_minimal_routes(self):
        self.assertEqual(
            self.call("session", token=self.token)["scope"]["stages"],
            ["plan", "execute"],
        )
        for path in (
            "objectives",
            "workers",
            "budget",
            "tasks",
            "tasks/1/files",
            "knowledge",
            "harnesses",
            "agent-keys",
        ):
            self.denied(path)
        for path in (
            "demo",
            "compare",
            "agent-keys",
            "tasks",
            "objectives",
            "tasks/1/files",
            "workers",
        ):
            self.denied(path, {})
        for change in (
            dict(stages=["verify"]),
            dict(model="other"),
            dict(harness="custom"),
            dict(literature=True),
        ):
            self.denied("workers/register", {**self.reg, **change})
        self.denied(
            "agent-keys", self.reg, issue(self.db, "pilot", "Student", "researcher")
        )

    def test_one_objective_key_skips_other_assignments(self):
        for description in ["Private study", "Shared study"]:
            row = self.call(
                "objectives", dict(objective=description, model="demo-model")
            )
        body = dict(self.reg, objective_id=row["id"])
        self.denied("agent-keys", body, self.other, 404)
        self.denied("agent-keys", dict(body, model="wrong"), self.lead, 400)
        token = self.call("agent-keys", body)["token"]
        session = self.call("workers/register", self.reg, token)
        self.assertEqual(self.call("workers")[0]["restricted_to"], row["id"])
        job = self.call("workers/poll", session, token)["job"]
        self.assertEqual(job["objective"], "Shared study")

    def test_revocation_mid_stage(self):
        self.call("objectives", dict(objective="Check arithmetic", model="demo-model"))
        session = self.call("workers/register", self.reg, self.token)
        job = self.call("workers/poll", session, self.token)["job"]
        self.assertEqual(job["stage"], "plan")
        url = f"agent-keys/{self.key['id']}/revoke"
        self.denied(url, {}, self.other, 404)
        self.assertEqual(self.call("agent-keys", token=self.other), [])
        self.assertNotIn(self.token, json.dumps(self.call("agent-keys")))
        self.denied("agent-keys/1/revoke", {}, self.lead, 404)
        self.call(url, {})
        self.assertIsNone(self.call("objectives")[0]["active"])
        self.assertEqual(self.call("workers"), [])
        self.denied("workers/submit", dict(session, lease=job["lease"]), status=401)
        self.assertEqual(self.call("agent-keys"), [])

    def test_parent_revocation_and_expiry(self):
        with sqlite3.connect(self.db) as db:
            issuer, ttl = db.execute(
                "select issuer,expires-issued from agent_keys a join credentials c on c.id=a.id"
            ).fetchone()
            self.assertLessEqual(ttl, 7200)
            db.execute("update credentials set expires=0 where id=?", (self.key["id"],))
        self.denied("session", status=401)
        new = self.call("agent-keys", self.reg)
        revoke(self.db, issuer)
        self.denied("session", token=new["token"], status=401)

    def test_runner_is_standalone(self):
        with make_server(0, self.db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                base = f"http://127.0.0.1:{srv.server_port}"
                path = self.root / "agent.pyz"
                with urlopen(base + "/agent.pyz") as r:
                    self.assertEqual(r.headers.get_filename(), "agent.pyz")
                    path.write_bytes(r.read())
                with ZipFile(path) as z:
                    self.assertTrue(all(x.endswith(".py") for x in z.namelist()))
                run = subprocess.run(
                    [sys.executable, "-I", str(path), "--doctor", "--url", base],
                    cwd=self.root,
                    env=dict(
                        os.environ,
                        RESEARCH_OS_TOKEN=issue(self.db, "pilot", "CPU", "worker"),
                    ),
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(self.call("workers"), [])
            finally:
                srv.shutdown()
