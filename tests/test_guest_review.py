"""A guest capability is good for one immutable snapshot and its comments."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from lab_access import Problem, digest, issue, revoke, rotate_member, transaction
from server import tasks

CREATE = "publications/review-create"
REVOKE = "publications/review-revoke"
LIST = "publications/reviews"


class GuestReview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "lab.db"
        self.owner = issue(self.db, "lab", "Student", "researcher")
        self.studio = self.call("managed/session", {}, self.owner)["token"]
        self.key = {"id": str(uuid4())}
        self.publication = dict(self.key, title="Experimental results", text="Code vs DQN")
        self.saved = self.call("publications", self.publication)
        self.link = self.call(CREATE, self.key)
        self.guest = self.link["token"]

    def call(self, route, data=None, token=None):
        return tasks(self.db, "/api/" + route, data, "Bearer " + (token or self.studio), True)

    def rejected(self, status, *args):
        with self.assertRaises(Problem) as err:
            self.call(*args)
        self.assertEqual(err.exception.status, status)

    def test_scope_and_privacy(self):
        self.call("publications", dict(self.publication, id=str(uuid4()), text="Secret"))
        snapshot = self.call("review", None, self.guest)
        self.assertEqual(snapshot, dict(title=self.saved["title"], text=self.saved["text"],
            created_at=self.saved["created_at"], expires_at=self.link["expires_at"], comments=[]))
        self.assertRegex(self.guest, r"^ros_review_[A-Za-z0-9_-]{43}$")
        self.assertNotIn(self.guest.encode(), self.db.read_bytes())
        with transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT secret_hash FROM review_links").fetchone()[0],
                             digest(self.guest))
        self.assertNotIn(self.guest, json.dumps(self.call(LIST)))
        for route, data in (("dashboard", None), ("session", None), ("sessions", None),
                            ("publications", None), ("publications/remove", self.key),
                            (LIST, None), (CREATE, self.key), (REVOKE, self.key)):
            self.rejected(401, route, data, self.guest)
        for token in (self.owner, self.studio, "ros_review_" + "X" * 43):
            self.rejected(401, "review", None, token)
        note = "Test higher noise. <script>alert(1)</script>"
        feedback = self.call("review", {"text": note}, self.guest)
        self.assertEqual(feedback["comments"][0]["text"], note)
        self.assertEqual(self.call(LIST)["reviews"][0]["comments"], feedback["comments"])
        self.assertNotIn(note, json.dumps(self.call("dashboard", None, self.owner)))
        self.assertIn(self.saved, self.call("publications"))

    def test_only_owner_can_grant_and_read_feedback(self):
        self.call("review", {"text":"secret feedback"}, self.guest)
        for project in ("lab", "another"):
            other = issue(self.db, project, "Another owner", "lead")
            self.assertEqual(self.call(LIST, None, other), {"reviews":[]})
            self.rejected(404, CREATE, self.key, other)
            self.call("publications", dict(self.publication, text="Other"), other)
            link = self.call(CREATE, self.key, other)
            result = self.call("review", None, link["token"])
            self.assertEqual(result["text"], "Other")
            self.assertEqual(result["comments"], [])
            self.call(REVOKE, self.key, other)
            self.call("publications/remove", self.key, other)
            self.assertEqual(self.call("review", None, self.guest)["comments"][0]["text"],
                             "secret feedback")
        worker = issue(self.db, "lab", "Worker", "worker")
        viewer = self.call("dashboard/login", {})["token"]
        for route, data in ((LIST, None), (REVOKE, self.key), (CREATE, self.key)):
            self.rejected(401, route, data, viewer)
            self.rejected(403, route, data, worker)

    def test_replace_revoke_withdraw(self):
        self.call("review", {"text":"first"}, self.guest)
        latest = self.call(CREATE, self.key)["token"]
        self.assertNotEqual(latest, self.guest)
        self.rejected(401, "review", None, self.guest)
        self.rejected(401, "review", {"text":"old"}, self.guest)
        self.assertEqual(self.call("review", None, latest)["comments"], [])
        self.call("review", {"text":"new"}, latest)
        for _ in range(2):
            self.assertEqual(self.call(REVOKE, self.key), dict(self.key, revoked=True))
        self.rejected(401, "review", None, latest)
        row, = self.call(LIST)["reviews"]
        self.assertFalse(row["active"])
        self.assertEqual([c["text"] for c in row["comments"]], ["first", "new"])
        fresh = self.call(CREATE, self.key)["token"]
        self.call("publications/remove", self.key)
        self.rejected(401, "review", None, fresh)
        self.rejected(404, CREATE, self.key)
        self.assertEqual(self.call(LIST), {"reviews":[]})
        with transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT * FROM review_comments").fetchall(), [])

    def test_limits_and_transactional_cap(self):
        for bad in ({"id":1}, {"text": " "}, {"text": "a" * 2001}, {"text": self.guest},
                    {"text": "x", "action": "approve"}, {"text": []}, {"text": "x\0y"}):
            self.rejected(400, "review", bad, self.guest)
        self.rejected(400, CREATE, self.publication)
        self.rejected(400, REVOKE, self.publication)
        self.rejected(404, LIST, {})
        self.rejected(404, CREATE, None)
        for i in range(49):
            self.call("review", {"text": str(i)}, self.guest)
        def comment(text):
            try:
                return len(self.call("review", {"text":text}, self.guest)["comments"])
            except Problem as error:
                return error.status
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(comment, ["a" * 2000, "b" * 2000])), [50,429])

    def test_link_lifetime_and_owner_credentials(self):
        expires = datetime.fromisoformat(self.link["expires_at"]).timestamp()
        self.assertAlmostEqual(expires - time.time(), 7 * 86400, delta=5)
        with patch("publication.time.time", return_value=expires + 1):
            self.rejected(401, "review", None, self.guest)
            self.assertFalse(self.call(LIST)["reviews"][0]["active"])
        new = rotate_member(self.db, 1, days=1)
        self.rejected(401, "review", None, self.guest)
        self.assertFalse(self.call(LIST, None, new)["reviews"][0]["active"])
        short = self.call(CREATE, self.key, new)
        self.assertLessEqual(datetime.fromisoformat(short["expires_at"]).timestamp(), time.time()+86400)
        revoke(self.db, 1)
        self.rejected(401, "review", None, short["token"])

    @unittest.skipUnless(find_spec("starlette") and find_spec("httpx"), "gateway dependencies")
    def test_gateway(self):
        from gateway import application
        from starlette.testclient import TestClient
        origin = "https://review.example"
        with TestClient(application(self.db, origin), base_url=origin) as c:
            self.assertEqual(c.get("/api/review?invalid=1").status_code, 401)
            c.headers.update({"Authorization": "Bearer " + self.guest})
            result = c.get("/api/review")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(result.headers["referrer-policy"], "no-referrer")
            self.assertEqual(c.post("/api/review", json={"text":"hi"},
                                    headers={"Origin":"https://other.example"}).status_code, 403)
            feedback = c.post("/api/review", json={"text":"Useful!"})
            self.assertEqual(len(feedback.json()["comments"]), 1)
            self.assertEqual(c.get("/api/dashboard").status_code, 401)
