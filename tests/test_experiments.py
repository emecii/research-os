import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from experiments import IMAGE, sha
from lab_access import Problem, issue
from server import tasks


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "lab.db"
        self.owner = issue(self.db, "lab", "Ada", "lead")
        self.peer = issue(self.db, "lab", "Ben", "researcher")
        self.sid = self.call("", dict(title="Demo", harness="codex", model="test"))[
            "id"
        ]
        self.key = self.post("key", persistent=True)["token"]
        self.post("file", name="data.txt", content="42")
        self.id = self.post("experiment", script="print(42)", files=["data.txt"])["id"]

    def call(self, path, data=None, user=None):
        return tasks(
            self.db,
            "/api/sessions" + path,
            data,
            "Bearer " + (user or self.owner),
            True,
        )

    def post(self, action, user=None, **data):
        return self.call(f"/{self.sid}/{action}", data, user)

    def get(self, rid, user=None):
        return self.call(f"/{self.sid}/experiment/{rid}", None, user)

    def poll(self):
        return self.post("experiment-poll", self.key)["job"]

    def finish(self, job, content="42", bad=False):
        result = dict(
            image_id="sha256:" + "f" * 64,
            image_digest=IMAGE,
            platform="linux/amd64",
            exit_code=0,
            duration_ms=5,
            stdout="42",
            stderr="",
            files=[
                dict(
                    name="result.txt",
                    content=content,
                    sha256="invalid" if bad else sha(content),
                )
            ],
        )
        return self.post(
            "experiment-finish", self.key, lease=job["lease"], result=result
        )

    def test_snapshot_replay_and_import(self):
        self.post("file", name="data.txt", content="0")
        job = self.poll()
        self.assertEqual(job["inputs"][0]["content"], "42")
        self.assertIsNone(self.poll())
        self.assertTrue(self.call("")["sessions"][0]["experiment_connected"])
        self.finish(job)
        for data, expected in [("42", True), ("43", False)]:
            new = self.post("replay", id=self.id)
            job = self.poll()
            self.assertEqual(job["input_sha256"], {"data.txt": sha("42")})
            self.finish(job, data)
            self.assertIs(self.get(new["id"])["match"], expected)
        self.post("import", id=self.id)
        files = {f["name"]: f["content"] for f in self.call("")["sessions"][0]["files"]}
        self.assertEqual(files["data.txt"], "0")
        self.assertEqual(files["run-1-result.txt"], "42")
        self.assertIn(sha("42"), files["run-1.json"])
        self.assertNotIn("inputs", json.loads(files["run-1.json"]))
        with self.assertRaises(Problem):
            self.post("import", id=self.id)

    def test_import_frozen_inputs_requires_opt_in_and_preserves_snapshot(self):
        self.post("file", name="data.txt", content="0")
        self.finish(self.poll())
        for who in (self.key, self.peer):
            with self.assertRaises(Problem):
                self.post("import", who, id=self.id, include_inputs=True)
        with self.assertRaises(Problem):
            self.post("import", id=self.id, include_inputs="yes")

        self.post("import", id=self.id, include_inputs=True)
        files = {f["name"]: f["content"] for f in self.call("")["sessions"][0]["files"]}
        self.assertEqual(files["data.txt"], "0")
        self.assertEqual(
            json.loads(files["run-1.json"])["inputs"],
            [{"name": "data.txt", "content": "42"}],
        )

    def test_large_frozen_inputs_import_fails_atomically(self):
        self.post("cancel-experiment", id=self.id)
        self.post("file", name="data.txt", content="\n" * 40_000)
        run = self.post("experiment", script="print(42)", files=["data.txt"])
        self.finish(self.poll())
        with self.assertRaises(Problem) as failure:
            self.post("import", id=run["id"], include_inputs=True)
        self.assertEqual(failure.exception.status, 413)
        self.assertIn("Download the run record", str(failure.exception))
        self.assertEqual(
            [f["name"] for f in self.call("")["sessions"][0]["files"]], ["data.txt"]
        )
        self.post("import", id=run["id"], include_inputs=False)

    def test_frozen_inputs_import_checks_remaining_workspace_capacity(self):
        self.post("cancel-experiment", id=self.id)
        self.post("file", name="data.txt", content="x" * 61_000)
        run = self.post("experiment", script="print(42)", files=["data.txt"])
        self.finish(self.poll())
        self.post("file", name="data.txt", content="y" * 8_000)
        self.post("file", name="other.txt", content="z" * 60_000)

        with self.assertRaises(Problem) as failure:
            self.post("import", id=run["id"], include_inputs=True)
        self.assertEqual(failure.exception.status, 413)
        self.assertIn("workspace file limit", str(failure.exception))
        self.assertEqual(
            [f["name"] for f in self.call("")["sessions"][0]["files"]],
            ["data.txt", "other.txt"],
        )
        self.post("import", id=run["id"])

    def test_scope_duplicate_and_cancellation(self):
        for who in [self.key, self.peer]:
            with self.assertRaises(Problem):
                self.get(self.id, who)
            with self.assertRaises(Problem):
                self.post("cancel-experiment", who, id=self.id)
        with self.assertRaises(Problem):
            self.post("experiment", script="print(0)")
        with self.assertRaises(Problem):
            self.post("experiment-poll", self.peer)
        job = self.poll()
        with self.assertRaises(Problem):
            self.finish(job, bad=True)
        self.post("cancel-experiment", id=self.id)
        with self.assertRaises(Problem):
            self.finish(job)
        self.assertEqual(self.get(self.id)["status"], "cancelled")

    def test_lost_runner_and_key_rotation(self):
        job = self.poll()
        self.post("disconnect")
        self.assertEqual(self.get(self.id)["status"], "failed")
        with self.assertRaises(Problem):
            self.finish(job)
        self.key = self.post("key")["token"]
        new = self.post("replay", id=self.id)
        self.poll()
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE experiments SET deadline=0")
        self.assertEqual(self.get(new["id"])["status"], "failed")
        self.assertIsNone(self.poll())

    def test_bad_inputs_and_keys(self):
        self.post("cancel-experiment", id=self.id)
        for files in [["absent"], ["data.txt", "data.txt"], "data.txt", [[]]]:
            with self.assertRaises(Problem):
                self.post("experiment", script="print(1)", files=files)
        with self.assertRaises(Problem):
            self.post("key", persistent="yes")
        self.assertIsNone(self.poll())
