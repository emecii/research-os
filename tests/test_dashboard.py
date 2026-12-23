"""The cloud reader only gets the projection, even with an active login."""
import json
import tempfile
import unittest

from lab_access import issue, revoke, Problem, authorized
from server import tasks
import sessions


class Dashboard(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = folder.name + "/test.db"
        self.owner = issue(self.db, "lab", "Teacher", "lead")
        self.peer = issue(self.db, "lab", "Student", "researcher")
        self.other = issue(self.db, "other", "Teacher", "lead")
        self.viewer = self.call("dashboard/login", {})["token"]
        self.sid = self.call("sessions", dict(title="Research question", harness="codex",
            model="demo", imported=dict(provider="codex", messages=[
                dict(role="assistant", text="Unpublished import")])) )["id"]
        self.path = f"sessions/{self.sid}/"
        with authorized(self.db, "Bearer " + self.owner) as (db, actor):
            row = sessions.owned(db, actor, self.sid)
            sessions.append_message(row, "user", "Unpublished question")
            sessions.append_message(row, "assistant", "Selected result")
            sessions.append_message(row, "assistant", "Unpublished reply")
            row["files"] = [dict(name="draft.txt",content="Unpublished notes")]
            sessions.save(db, row)

    def call(self, route="dashboard", data=None, key=None):
        return tasks(self.db, "/api/" + route, data, "Bearer " + (key or self.owner), True)

    def test_scoped(self):
        self.assertEqual(self.call(key=self.viewer)["studies"], [])
        for uri, body in [("sessions", None), ("handoffs", None), ("tasks", None),
                          ("dashboard/login", {}), (self.path + "key", {}),
                          (self.path + "dashboard", dict(message_id=3,visible=True))]:
            with self.assertRaises(Problem):
                self.call(uri, body, self.viewer)
        for mid in [1, 2, 5, True]:
            with self.assertRaises(Problem):
                self.call(self.path + "dashboard", dict(message_id=mid, visible=True))
        for _ in range(2):
            self.call(self.path + "dashboard", dict(message_id=3, visible=True))
        doc = self.call(key=self.viewer)
        self.assertNotIn("Unpublished", json.dumps(doc))
        reports = doc["studies"][0]["reports"]
        self.assertEqual([r["text"] for r in reports], ["Selected result"])
        self.assertEqual(self.call(key=self.peer)["studies"], [])
        self.assertEqual(self.call(key=self.other)["studies"], [])
        self.call(self.path + "dashboard", dict(message_id=3, visible=False))
        self.assertEqual(self.call(key=self.viewer)["studies"], [])
        self.call("dashboard/logout", {}, self.viewer)
        with self.assertRaises(Problem):
            self.call(key=self.viewer)
        self.call()

    def test_revoked_member(self):
        revoke(self.db, 1)
        with self.assertRaises(Problem):
            self.call(key=self.viewer)

    def test_private_approval_and_synthesis(self):
        peer = next(m["id"] for m in self.call("sessions")["members"] if m["name"] == "Student")
        hid, = self.call("handoffs/delegate", dict(session_id=self.sid, request_key="batch",
            tasks=[dict(message_id=3, title="Audit", brief="Unpublished brief",
                        criteria="Unpublished criteria", assignee_id=peer)], synthesize=True))
        path = f"handoffs/{hid}/"
        child = self.call(path+"continue", dict(harness="claude",model="test"), self.peer)
        cid = self.call(path+"submit", dict(session_id=child["id"], summary="Arithmetic agrees"),
                        self.peer)["contributions"][0]["id"]
        doc = self.call(key=self.viewer)
        self.assertNotIn("Arithmetic agrees", json.dumps(doc))
        self.assertEqual(doc["studies"][0]["review"], 1)
        self.call(path+"review", dict(contribution_id=cid,decision="accept",note="Unpublished note"))
        key = self.call(self.path+"key", {})["token"]
        job = self.call(self.path+"poll", {}, key)["job"]
        self.call(self.path+"finish", dict(lease=job["lease"], text="Final result", done=True), key)
        row = self.call(key=self.viewer)["studies"][0]
        self.assertNotIn("Unpublished", json.dumps(row))
        self.assertEqual(row["accepted"], 1)
        self.assertEqual(row["findings"][0]["summary"], "Arithmetic agrees")
        self.assertEqual(row["reports"][0]["sources"], [dict(task_id=hid,contribution_id=cid)])
        self.assertEqual(self.call(key=self.peer)["studies"], [])
