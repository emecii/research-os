import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from server import make_server


TASK = dict(title="Check a sample", description="Describe the sample",
            criteria=["Count every row"], model="cpu-test")
CLAIM = dict(worker="local-a", model="cpu-test")


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.temp.name) / "tasks.db"
        cls.server = make_server(0, cls.db)
        cls.thread = threading.Thread(target=cls.server.serve_forever)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()
        cls.temp.cleanup()

    def request(self, route="", data=None, expected=200, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request("GET" if data is None else "POST", "/api/tasks" + route,
                         body=None if data is None else json.dumps(data),
                         headers={"Content-Type": "application/json", **headers})
            response = conn.getresponse()
            body = json.load(response)
            self.assertEqual(response.status, expected, body)
            if expected >= 400:
                self.assertIn("error", body)
            return body
        finally:
            conn.close()

    def create(self, **overrides):
        return "/" + str(self.request("", {**TASK, **overrides}, 201)["id"])

    def test_review_cycle(self):
        path = self.create()
        self.request(path + "/claim", dict(CLAIM, model="other"), 409)
        lease = self.request(path + "/claim", CLAIM)["lease"]
        self.request(path + "/progress", dict(lease="bogus", message="x"), 403)
        update = self.request(path + "/progress", dict(lease=lease, message="Counting"))
        self.assertNotIn("lease", update)
        self.assertNotIn(lease, json.dumps(self.request()))
        result = dict(lease=lease, findings="Sample is empty", artifacts=["https://github.com/org/repo"])
        self.request(path + "/submit", dict(result, artifacts=["javascript:alert(1)"]), 400)
        self.assertEqual(self.request(path + "/submit", result)["status"], "review")
        self.request(path + "/submit", result, 409)
        opened = self.request(path + "/reopen", {"message": "Double-check sample"})
        self.assertEqual(opened["status"], "open")
        self.assertEqual(opened["submissions"][0]["findings"], result["findings"])
        self.assertEqual(opened["findings"], "")
        result["lease"] = self.request(path + "/claim", CLAIM)["lease"]
        self.request(path + "/submit", result)
        accepted = self.request(path + "/accept", {"message": "Verified"})
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(len(accepted["submissions"]), 2)
        self.request(path + "/claim", CLAIM, 409)

    def test_racing_claims(self):
        path = self.create(model="any")

        def claim(index):
            connection = HTTPConnection(*self.server.server_address, timeout=5)
            try:
                connection.request("POST", "/api/tasks" + path + "/claim",
                                   json.dumps(dict(CLAIM, worker=str(index))),
                                   {"Content-Type": "application/json"})
                return connection.getresponse().status
            finally:
                connection.close()

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sorted(pool.map(claim, range(4))), [200, 409, 409, 409])

    def test_expiry_and_release(self):
        path = self.create()
        old = self.request(path + "/claim", CLAIM)["lease"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE tasks SET expiry=0 WHERE id=?", (int(path[1:]),))
        self.assertEqual(self.request()[0]["status"], "open")
        new = self.request(path + "/claim", CLAIM)["lease"]
        self.request(path + "/release", dict(lease=old, message="stale"), 403)
        released = self.request(path + "/release", dict(lease=new, message="offline"))
        self.assertEqual(released["status"], "open")

    def test_request_boundaries(self):
        self.request("", dict(TASK, gpu=True), 400)
        self.request("", dict(TASK, criteria=[]), 400)
        self.request("", dict(TASK, title="  "), 400)
        self.request("", [], 400)
        self.request("", TASK, 415, **{"Content-Type": "text/plain"})
        self.request("", TASK, 403, Origin="https://other.example")
        self.request("", expected=403, Host="other.example")
        self.request("/999999/claim", CLAIM, 404)
