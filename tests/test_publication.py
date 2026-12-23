"""The desktop can publish an exact selection without uploading a workspace."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from lab_access import Problem, initialize, issue, rotate_member, transaction
from server import tasks


class Publications(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "board.db"
        self.owner = issue(self.db, "lab", "Member", "researcher")
        self.lead = issue(self.db, "lab", "Member", "lead")
        self.other = issue(self.db, "other", "Member", "researcher")
        self.pub = dict(id=str(uuid4()), title="均值 · Mean", text="  **Mean** 9\n\n> n=5\n")
        self.remove = dict(id=self.pub["id"])

    def call(self, path="publications", data=None, token=None):
        return tasks(self.db, "/api/" + path, data, "Bearer " + (token or self.owner), True)

    def rejected(self, code, *args, **kwargs):
        with self.assertRaises(Problem) as error:
            self.call(*args, **kwargs)
        self.assertEqual(error.exception.status, code)

    def test_only_selected_report_is_projected(self):
        viewer = self.call("dashboard/login", {})["token"]
        saved = self.call(data=dict(self.pub, id=self.pub["id"].upper()))
        self.assertEqual({k: saved[k] for k in self.pub}, self.pub)
        self.assertIsNotNone(datetime.fromisoformat(saved["created_at"]).tzinfo)
        self.assertEqual(self.call(data=self.pub), saved)
        self.assertEqual(self.call(), [saved])
        study, = self.call("dashboard", token=viewer)["studies"]
        key = "publication-" + self.pub["id"]
        self.assertEqual(study["id"], key)
        self.assertEqual(study["reports"], [dict(saved, id=key, sources=[])])
        self.assertEqual(study["findings"], [])
        self.assertEqual(study["total"], 0)
        self.assertEqual(self.call("sessions")["sessions"], [])
        self.call("publications/remove", self.remove)
        self.assertEqual(self.call("dashboard", token=viewer)["studies"], [])
        with transaction(self.db) as db:
            self.assertEqual(
                db.execute("SELECT title,text,created_at FROM publications").fetchall(),
                [(None, None, None)],
            )

    def test_retries_cannot_overwrite_or_revive(self):
        saved = self.call(data=self.pub)
        self.rejected(409, data=dict(self.pub, text=self.pub["text"].strip()))
        self.rejected(409, data=dict(self.pub, title="Alternate"))
        self.assertEqual(self.call(), [saved])
        for key in (self.remove, dict(id=str(uuid4()))):
            for _ in range(2):
                self.assertEqual(self.call("publications/remove", key), dict(key, removed=True))
            self.rejected(409, data=dict(self.pub, **key))
        self.assertEqual(self.call(), [])
        self.assertEqual(self.call("dashboard")["studies"], [])

    def test_racing_publications_and_removal(self):
        with ThreadPoolExecutor(5) as pool:
            copies = list(pool.map(lambda _: self.call(data=self.pub), range(5)))
            self.assertEqual(copies, self.call() * 5)
            requests = [
                pool.submit(self.call, "publications", self.pub),
                pool.submit(self.call, "publications/remove", self.remove),
            ]
            self.assertTrue(requests[1].result()["removed"])
            try:
                requests[0].result()
            except Problem as exc:
                self.assertEqual(exc.status, 409)
        self.assertEqual(self.call(), [])
        self.rejected(409, data=self.pub)

    def test_same_uuid_different_owners_and_projects(self):
        saved = self.call(data=self.pub)
        for member in (self.lead, self.other):
            self.assertEqual(self.call(token=member), [])
            self.assertEqual(self.call("dashboard", token=member)["studies"], [])
            self.call(data=dict(self.pub, text="Other member"), token=member)
            self.call("publications/remove", self.remove, member)
            self.assertEqual(self.call(), [saved])
        self.assertNotIn("Other member", json.dumps(self.call("dashboard")))

    def test_identity_survives_rotation_without_authorizing_old_keys(self):
        identity = self.call("publications/identity")
        self.assertEqual(identity, dict(member=1, project="lab", name="Member"))
        self.assertNotEqual(identity, self.call("publications/identity", token=self.lead))
        saved = self.call(data=self.pub)
        replacement = rotate_member(self.db, identity["member"])
        self.rejected(401, "publications/identity")
        self.rejected(401, "publications/remove", self.remove)
        self.assertEqual(self.call("publications/identity", token=replacement), identity)
        self.assertEqual(self.call(token=replacement), [saved])

    def test_reject_nonpersonal_credentials(self):
        worker = issue(self.db, "lab", "Worker", "worker")
        agent = self.call("agent-keys", dict(
            name="CPU", harness="cpu", model="cpu", stages=["plan"]
        ), self.lead)["token"]
        viewer = self.call("dashboard/login", {})["token"]
        sid = self.call("sessions", dict(title="Local", harness="codex", model="demo"))["id"]
        runner = self.call(f"sessions/{sid}/key", {})["token"]
        for path, data in (
            ("publications/identity", None), ("publications", None),
            ("publications", self.pub), ("publications/remove", self.remove),
        ):
            for token in (worker, agent, runner):
                self.rejected(403, path, data, token)
            self.rejected(401, path, data, viewer)
        local = self.db.with_name("demo.db")
        initialize(local, shared=False)
        with self.assertRaises(Problem) as error:
            tasks(local, "/api/publications", self.pub)
        self.assertEqual(error.exception.status, 403)
        self.assertEqual(tasks(local, "/api/dashboard")["studies"], [])

    def test_strict_input_and_limits(self):
        for invalid in (None, 4, False, "not-a-uuid", self.pub["id"].replace("-", "")):
            self.rejected(400, data=dict(self.pub, id=invalid))
            self.rejected(400, "publications/remove", dict(id=invalid))
        for fields in (
            dict(title="  "), dict(text="\n"), dict(title="A" * 181),
            dict(text="X" * 64001), dict(text="secret\0"), dict(text="\ud800"),
            dict(text=[]), dict(title=None), dict(session_id=1), dict(member=2),
            dict(project="other"), dict(files=[]), dict(metadata={}),
        ):
            self.rejected(400, data=dict(self.pub, **fields))
        self.rejected(400, "publications/remove", self.pub)
        self.rejected(404, "publications/remove")
        self.rejected(404, "publications/identity", {})
        self.assertEqual(self.call(), [])
        edge = dict(self.pub, title="A" * 180, text="B" * 64000)
        self.assertEqual(self.call(data=edge)["text"], edge["text"])
