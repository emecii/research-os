import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

import lab_access
from server import initialize, make_server, Problem, tasks


BRIEF = dict(title="Measure", description="Compare samples", criteria=["Report n"], model="cpu")
CLAIM = dict(worker="lab", model="cpu")


class AccessTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.path = Path(home.name) / "lab.db"
        self.tokens = {name: "Bearer " + lab_access.issue(self.path, project, name, role)
                       for name, project, role in [
                           ("PI", "a", "lead"), ("RA", "a", "researcher"),
                           ("CPU", "a", "worker"), ("Other", "b", "lead")]}
        self.call("RA", data=BRIEF)

    def call(self, who, suffix="", data=None):
        return tasks(self.path, "/api/tasks" + suffix, data, self.tokens.get(who), shared=True)

    def denied(self, expected, *args, **kwargs):
        with self.assertRaises(Problem) as error:
            self.call(*args, **kwargs)
        self.assertEqual(error.exception.status, expected)

    def test_isolation(self):
        self.denied(401, None)
        self.assertEqual(self.call("Other"), [])
        self.denied(404, "Other", "/1/claim", CLAIM)
        self.denied(404, "Other", "/1/comment", {"message": "hidden"})
        self.denied(400, "PI", "", dict(BRIEF, project="b"))
        self.assertEqual(self.call("PI")[0]["events"][0]["actor"], "RA")
        self.denied(403, "CPU", "", BRIEF)
        self.denied(403, "CPU", "/1/comment", {"message": "hidden"})
        self.denied(403, "RA", "/1/cancel", {})
        self.denied(403, "RA", "/1/accept", {})
        self.denied(403, "CPU", "/1/reopen", {})

    def test_owner_and_comments(self):
        result = self.call("CPU", "/1/claim", CLAIM)
        update = dict(lease=result["lease"], message="Progress")
        self.denied(403, "RA", "/1/progress", update)
        self.denied(400, "CPU", "/1/progress", dict(update, actor="PI"))
        self.call("RA", "/1/comment", {"message": "Question"})
        self.call("CPU", "/1/progress", update)
        self.call("CPU", "/1/submit", dict(lease=result["lease"], findings="0"))
        decision = self.call("PI", "/1/accept", {"message": "Checked"})
        self.assertEqual(decision["events"][2]["actor"], "RA")
        self.assertEqual(decision["events"][-1]["actor"], "PI")
        self.assertEqual(decision["submissions"][0]["actor"], "CPU")
        self.assertNotIn(result["lease"], json.dumps(decision))

    def test_revocation_and_expiry(self):
        self.call("CPU", "/1/claim", CLAIM)
        lab_access.revoke(self.path, 3)
        self.denied(401, "CPU")
        self.assertEqual(self.call("PI")[0]["status"], "open")
        self.call("RA", "/1/claim", CLAIM)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE credentials SET expires=0 WHERE name='RA'")
        self.denied(401, "RA")
        self.assertEqual(self.call("PI")[0]["status"], "open")
        for token in self.tokens.values():
            self.assertNotIn(token[7:].encode(), self.path.read_bytes())

    def test_revocation_races_claim(self):
        def claim():
            try:
                self.call("CPU", "/1/claim", CLAIM)
            except Problem as error:
                self.assertEqual(error.status, 401)
        with ThreadPoolExecutor(2) as pool:
            pending = pool.submit(claim)
            pool.submit(lab_access.revoke, self.path, 3).result()
            pending.result()
        self.assertEqual(self.call("PI")[0]["status"], "open")

    def test_cancel_invalidates_claim(self):
        lease = self.call("CPU", "/1/claim", CLAIM)["lease"]
        self.call("PI", "/1/cancel", {"message": "Stop"})
        self.denied(409, "CPU", "/1/submit", {"findings": "late", "lease": lease})
        self.denied(409, "CPU", "/1/claim", CLAIM)
        self.assertEqual(self.call("PI")[0]["status"], "cancelled")

    def test_no_mode_downgrade_or_legacy_merge(self):
        with self.assertRaises(Problem):
            initialize(self.path, shared=False)
        with self.assertRaises(Problem):
            tasks(self.path, "/api/tasks")
        legacy = self.path.with_name("old.db")
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, payload TEXT, digest BLOB, expiry REAL)")
            db.execute("INSERT INTO tasks (id,payload) VALUES (1,?)", (json.dumps({"id": 1}),))
        with self.assertRaises(Problem):
            initialize(legacy, shared=True)
        initialize(legacy, shared=False)
        self.assertEqual(tasks(legacy, "/api/tasks"), [{"id": 1}])
        with self.assertRaises(Problem):
            lab_access.issue(legacy, "a", "PI", "lead")

    def test_shared_http(self):
        origin = "https://lab.example"
        with make_server(0, self.path, shared=True, origin=origin) as app:
            thread = threading.Thread(target=app.serve_forever, daemon=True)
            thread.start()
            try:
                for auth, source, status in [(None, origin, 401), ("Bearer invalid", origin, 401),
                                             (self.tokens["PI"], "https://outside.example", 403),
                                             (self.tokens["PI"], origin, 200)]:
                    headers = {"Host": "lab.example", "Origin": source}
                    if auth:
                        headers["Authorization"] = auth
                    with closing(HTTPConnection(*app.server_address, timeout=3)) as conn:
                        conn.request("GET", "/api/session", headers=headers)
                        response = conn.getresponse()
                        self.assertEqual(response.status, status)
                        if status == 200:
                            self.assertEqual(json.load(response), dict(project="a", role="lead", name="PI"))
            finally:
                app.shutdown()
                thread.join()
