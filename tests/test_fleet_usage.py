import json
import tempfile
import unittest
from unittest.mock import patch

from lab_access import Problem, issue
from reasoning import perform
from server import tasks


class Usage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = tmp.name + "/lab.db"
        self.pi = issue(self.path, "a", "Lab", "lead")
        self.other = issue(self.path, "b", "Peer", "lead")
        self.reg = dict(name="private name", model="cpu", harness="cpu", stages=["plan"])
        self.key = self.call("agent-keys", self.reg)["token"]

    def call(self, route, data=None, key=None):
        return tasks(self.path, "/api/" + route, data, "Bearer " + (key or self.pi), True)

    def test_scope(self):
        with self.assertRaises(Problem) as denied:
            self.call("workers/usage", key=self.key)
        self.assertEqual(denied.exception.status, 403)
        session = self.call("sessions", dict(title="Private", model="demo", harness="codex"))
        runner = self.call(f"sessions/{session['id']}/key", {})["token"]
        for route in ("workers/usage", "workers/policy"):
            with self.assertRaises(Problem) as denied:
                self.call(route, key=runner)
            self.assertEqual(denied.exception.status, 403)

    def test_attempts(self):
        session = self.call("workers/register", self.reg, self.key)
        def start():
            oid = self.call("objectives", dict(
                objective="Compare average latency", context="Baseline: 1,2,3\nCandidate: 1,2,4",
                timeout=60, model="cpu"))["id"]
            return oid, self.call("workers/poll", session, self.key)["job"]
        import time
        base = int(time.time()) // 86400 * 86400 + 3600
        with patch("objectives.time.time", return_value=base) as clock:
            oid, job = start()
            clock.return_value += 5
            self.assertEqual(self.call("workers/usage")["wall_seconds"], 5)
            self.call("workers/submit", dict(**session, lease=job["lease"],
                      output=perform(job, "cpu", "cpu", 15)), self.key)
            oid, _ = start()
            clock.return_value += 2
            self.call(f"objectives/{oid}/cancel", {})
            start()
            clock.return_value += 600
            summary = self.call("workers/usage")
            self.assertEqual(summary["by_harness"], [dict(harness="cpu", started=3,
                succeeded=1, failed=1, stopped=1, running=0, wall_seconds=67)])
            self.assertNotIn("private name", json.dumps(summary))
            self.assertEqual(self.call("workers/usage", key=self.other)["started"], 0)
            clock.return_value += 86400
            self.assertEqual(self.call("workers/usage")["started"], 0)
