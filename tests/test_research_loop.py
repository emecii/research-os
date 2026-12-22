"""Shared-mode API checks for loop ownership, budget accounting and real receipt context."""

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from experiments import IMAGE, sha
from lab_access import Problem, issue
from server import tasks


class LoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "lab.db"
        self.owner = issue(self.db, "lab", "Lead", "lead")
        self.peer = issue(self.db, "lab", "Peer", "researcher")
        sid = self.api("", {"title": "Demo", "harness": "codex", "model": "test"})["id"]
        self.base = f"/{sid}/"
        self.key = self.post("key")["token"]
        self.post("file", name="limit.txt", content="42")
        self.post("file", name="notes.txt", content="PRIVATE-CANARY")
        self.config = {
            "goal": "Count squares",
            "criteria": "Use a CSV",
            "files": ["limit.txt"],
            "max_runs": 2,
            "max_calls": 3,
            "max_seconds": 300,
        }

    def api(self, path, data=None, user=None):
        return tasks(
            self.db,
            "/api/sessions" + path,
            data,
            "Bearer " + (user or self.owner),
            True,
        )

    def post(self, action, user=None, **body):
        return self.api(self.base + action, body, user)

    def start(self, **overrides):
        return self.post("loop-start", **{**self.config, **overrides})

    def current(self):
        return self.api("")["sessions"][0]

    def model(self):
        return self.post("poll", self.key, autonomy=True)["job"]

    def propose(self, job, code="print(42)"):
        return self.post(
            "finish",
            self.key,
            lease=job["lease"],
            done=True,
            files=[],
            text=json.dumps(
                {"action": "run", "script": code, "summary": "Check by enumeration"}
            ),
        )

    def claim(self):
        return self.post("experiment-poll", self.key, autonomy=True)["job"]

    def receipt(self, run, exit_code=0):
        result = {
            "image_digest": IMAGE,
            "image_id": "sha256:" + "1" * 64,
            "duration_ms": 500,
            "platform": "linux/arm64",
            "exit_code": exit_code,
            "stdout": "OBSERVED-42",
            "stderr": "",
            "files": [
                {"name": "numbers.csv", "content": "x,42", "sha256": sha("x,42")}
            ],
        }
        self.post("experiment-finish", self.key, lease=run["lease"], result=result)

    def test_revise_inspect_and_archive(self):
        self.start()
        self.assertIsNone(self.post("poll", self.key)["job"])
        first = self.model()
        self.assertTrue(first["autonomous"])
        self.assertIn("limit.txt", first["prompt"])
        self.assertNotIn("PRIVATE-CANARY", first["prompt"])
        self.propose(first)
        self.assertIsNone(self.model())
        self.assertIsNone(self.post("experiment-poll", self.key)["job"])
        run = self.claim()
        self.assertTrue(run["autonomous"])
        self.assertEqual(run["inputs"], [{"name": "limit.txt", "content": "42"}])
        self.receipt(run, 1)
        second = self.model()
        self.assertIn("OBSERVED-42", second["prompt"])
        self.assertIn("x,42", second["prompt"])
        self.propose(second, "print(43)")
        self.receipt(self.claim())
        final = self.model()
        self.assertIn("final inspection", final["prompt"])
        self.assertIn("print(43)", final["prompt"])
        self.post(
            "finish",
            self.key,
            lease=final["lease"],
            done=True,
            files=[],
            text='{"action":"finish","summary":"Run 2 passed."}',
        )
        loop = self.current()["loop"]
        self.assertEqual(
            (loop["status"], loop["calls"], loop["runs"]), ("completed", 3, 2)
        )
        self.assertEqual(self.current()["messages"][-1]["text"], "Run 2 passed.")
        self.assertIsNone(self.model())
        self.start()
        history = self.api(self.base + "loop-history")["loops"]
        self.assertEqual([h["id"] for h in history], [2, 1])
        self.assertEqual(history[-1], loop)

    def test_strict_approval_ownership_and_lock(self):
        for override in [
            {"max_runs": 0},
            {"max_calls": True},
            {"max_calls": 13},
            {"max_seconds": 2},
            {"files": ["bogus"]},
            {"files": ["limit.txt", "limit.txt"]},
            {"criteria": ""},
            {"extra": 1},
        ]:
            with self.assertRaises(Problem):
                self.start(**override)
        for user in [self.peer, self.key]:
            with self.assertRaises(Problem):
                self.post("loop-start", user, **self.config)
            with self.assertRaises(Problem):
                self.api(self.base + "loop-history", user=user)
        self.start()
        with self.assertRaises(Problem):
            self.start()
        with self.assertRaises(Problem):
            self.post("file", name="limit.txt", content="7")
        with self.assertRaises(Problem):
            self.post("experiment", script="print(999)")
        with self.assertRaises(Problem):
            self.post("loop-stop", self.peer)
        self.assertTrue(self.current()["loop"]["active"])

    def test_refuses_last_call_proposal_and_excess_run(self):
        for limits in [{"max_calls": 2}, {"max_runs": 1}]:
            self.start(**limits)
            self.propose(self.model())
            self.receipt(self.claim())
            self.propose(self.model())
            loop = self.current()["loop"]
            self.assertEqual(
                (loop["status"], loop["calls"], loop["runs"]), ("exhausted", 2, 1)
            )
            self.assertIsNone(self.model())
            self.assertIsNone(self.claim())
            with self.assertRaises(Problem):
                self.post("retry")

    def test_expiry_during_wait_and_active_run(self):
        loop = self.start(max_seconds=30)
        with patch("research_loop.time.time", return_value=loop["deadline"] + 1):
            self.assertIsNone(self.model())
        self.assertEqual(self.current()["loop"]["calls"], 0)
        loop = self.start(max_seconds=30)
        self.propose(self.model())
        run = self.claim()
        with patch("research_loop.time.time", return_value=loop["deadline"] + 1):
            self.assertEqual(self.current()["loop"]["status"], "exhausted")
        with self.assertRaises(Problem):
            self.receipt(run)
        self.assertEqual(self.current()["experiments"][0]["status"], "cancelled")

    def test_concurrent_leases_charge_once_stop_rejects_late_writes(self):
        self.start()
        with ThreadPoolExecutor(3) as pool:
            jobs = list(filter(None, pool.map(lambda _: self.model(), range(3))))
        self.assertEqual(len(jobs), 1)
        self.assertEqual(self.current()["loop"]["calls"], 1)
        self.propose(jobs[0])
        with self.assertRaises(Problem):
            self.propose(jobs[0])
        with ThreadPoolExecutor(3) as pool:
            runs = list(filter(None, pool.map(lambda _: self.claim(), range(3))))
        self.assertEqual(len(runs), 1)
        self.post("loop-stop")
        with self.assertRaises(Problem):
            self.receipt(runs[0])
        self.assertEqual(self.current()["loop"]["status"], "stopped")
        self.start()
        job = self.model()
        self.post("stop")
        with self.assertRaises(Problem):
            self.propose(job)
        self.assertIsNone(self.claim())

    def test_invalid_decision_does_not_write_files_or_schedule(self):
        for text, files in [
            ("not-json", []),
            ('{"action":"run","summary":"x","script":"x","files":["notes.txt"]}', []),
            (
                '{"action":"finish","summary":"nope"}',
                [{"name": "leak", "content": "x"}],
            ),
        ]:
            self.start()
            self.post(
                "finish",
                self.key,
                lease=self.model()["lease"],
                text=text,
                files=files,
                done=True,
            )
            self.assertEqual(self.current()["loop"]["status"], "failed")
            self.assertEqual(len(self.current()["files"]), 2)
            self.assertIsNone(self.claim())

    def test_expired_lease_is_not_reclaimed(self):
        self.start()
        self.model()
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE session_leases SET expires=0")
        self.assertIsNone(self.model())
        self.assertEqual(self.current()["loop"]["status"], "failed")
        self.start()
        self.propose(self.model())
        self.claim()
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE experiments SET deadline=0")
        self.assertIsNone(self.claim())
        self.assertEqual(self.current()["loop"]["status"], "failed")

    def test_disconnect_stops_both_running_phases(self):
        for phase in ("model", "experiment"):
            self.start()
            job = self.model()
            if phase == "experiment":
                self.propose(job)
                self.claim()
            self.post("disconnect")
            self.assertEqual(self.current()["loop"]["status"], "stopped")
            with self.assertRaises(Problem):
                self.model()
            self.key = self.post("key")["token"]
            self.assertIsNone(self.claim())
            self.assertIsNone(self.model())

    def test_project_ceiling_beats_remaining_loop_allowance(self):
        self.start()
        self.propose(self.model())
        self.receipt(self.claim())
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE allocation SET used=daily_limit")
        self.assertIsNone(self.model())
        loop = self.current()["loop"]
        self.assertEqual(loop["calls"], 1)
        self.assertEqual(loop["status"], "failed")
        self.assertIn("daily", loop["reason"])
