import base64
import hashlib
import tempfile
import unittest

import lab_access
from server import tasks, Problem


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.path = home.name + "/lab.db"
        self.tokens = {
            name: "Bearer " + lab_access.issue(self.path, project, name, role)
            for name, project, role in [
                ("PI", "a", "lead"),
                ("RA", "a", "researcher"),
                ("CPU", "a", "worker"),
                ("Other", "b", "lead"),
            ]
        }
        self.data = {"name": "result.txt", "content": "YWJj"}

    def call(self, route, data=None, user="PI"):
        return tasks(
            self.path,
            "/api/" + route,
            data,
            authorization=self.tokens[user],
            shared=True,
        )

    def test_snapshot_isolation(self):
        sample = self.call("demo", {})
        self.assertEqual(sample["status"], "review")
        self.assertNotIn("lease", sample)
        path = "tasks/1/files"
        file = self.call(path, self.data, "RA")
        self.assertEqual(file["sha256"], hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(self.call(path, self.data, "RA"), file)
        self.assertEqual(len(self.call(path)), 1)
        self.assertEqual(self.call(path + "/1")["content"], "YWJj")
        for route, data, user in [
            (path, None, "Other"),
            (path + "/1", None, "Other"),
            (path, self.data, "CPU"),
            ("demo", {}, "RA"),
        ]:
            with self.assertRaises(Problem):
                self.call(route, data, user)
        self.call("tasks/1/accept", {"message": "OK"})
        with self.assertRaises(Problem):
            self.call(path, self.data)
        self.assertEqual(len(self.call(path)), 1)

    def test_attachment_during_run(self):
        self.call("demo", {})
        self.call("tasks/1/reopen", {"message": "Recheck"})
        run = self.call("tasks/1/claim", {"model": "demo", "worker": "CPU"}, "CPU")
        for bad in [
            dict(self.data, name="../file"),
            dict(self.data, content="?"),
            dict(self.data, content=base64.b64encode(bytes(350 * 1024 + 1)).decode()),
        ]:
            with self.assertRaises(Problem):
                self.call("tasks/1/files", bad)
        self.call("tasks/1/files", self.data)
        completed = self.call(
            "tasks/1/submit", {"lease": run["lease"], "findings": "Repeated"}, "CPU"
        )
        self.assertEqual(len(completed["submissions"]), 2)

    def test_inline_comparison(self):
        payload = dict(title="Compare", baseline=[4, 5, 6], candidate=[1, 2, 20])
        with self.assertRaises(Problem):
            self.call("compare", payload, "RA")
        with self.assertRaises(Problem):
            self.call("compare", dict(payload, candidate=[]))
        result = self.call("compare", payload)
        self.assertEqual(result["status"], "review")
        self.assertIn("direction changed", result["findings"])
        self.assertEqual(len(self.call("tasks")), 1)
