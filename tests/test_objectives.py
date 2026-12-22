import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lab_access import Problem, issue, revoke
from reasoning import perform
from server import tasks

GOAL = dict(
    objective="Compare the average latency. Is it robust to outliers?",
    context="Baseline: 4,5,6\nCandidate: 1,2,20",
    max_steps=3,
    budget=5,
)


class Objectives(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.tokens = {
            name: "Bearer " + issue(self.path, project, name, role)
            for name, project, role in (
                ("PI", "a", "lead"),
                ("Lab", "a", "worker"),
                ("Audit", "a", "worker"),
                ("Other", "b", "lead"),
            )
        }
        self.research = self.register("Lab")
        self.peer = self.register("Audit", ["verify"])

    def request(self, route, data=None, who="PI"):
        return tasks(
            self.path,
            "/api/" + route,
            data,
            authorization=self.tokens[who],
            shared=True,
        )

    def register(self, name, stages=None):
        return self.request(
            "workers/register",
            dict(
                name=name,
                stages=stages or ["plan", "execute", "verify"],
                model="cpu",
                harness="cpu",
            ),
            name,
        )

    def send(self, action, session, who="Lab", **kw):
        return self.request("workers/" + action, {**session, **kw}, who)

    def poll(self, session=None, who="Lab"):
        return self.send("poll", session or self.research, who)["job"]

    def perform_stage(self, job, session=None, who="Lab", tamper=False):
        output = perform(job, "cpu", "cpu", 15)
        if tamper:
            output["summary"] = "All observations show a 100x improvement."
        self.send(
            "submit", session or self.research, who, lease=job["lease"], output=output
        )

    def test_tamper_and_separation(self):
        self.request("objectives", GOAL)
        for i in range(4):
            self.perform_stage(self.poll(), tamper=i == 2)
        self.assertIsNone(self.poll())
        self.assertIsNone(self.poll(self.register("Lab")))
        self.perform_stage(self.poll(self.peer, "Audit"), self.peer, "Audit")
        result = self.request("objectives")[0]
        self.assertEqual(result["verification"]["verdict"], "disputed")
        self.assertEqual(result["used"], 5)
        self.assertNotIn("lease", json.dumps(result))
        self.assertEqual(self.request("objectives", who="Other"), [])
        self.assertEqual(self.request("workers", who="Other"), [])
        self.assertEqual(self.request("budget", who="Other")["used"], 0)

    def test_atomic_reservation_and_cancellation(self):
        self.request("objectives", GOAL)
        self.request("objectives", GOAL)
        self.request("budget", dict(concurrency=1, daily_limit=2))
        sessions = [self.register("Lab") for _ in range(6)]
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(self.poll, sessions))
        self.assertEqual(sum(r is not None for r in results), 1)
        i = next(n for n, v in enumerate(results) if v)
        job = results[i]
        self.assertEqual(self.request("budget")["running"], 1)
        self.request(f"objectives/{job['objective_id']}/cancel", {})
        self.assertFalse(
            self.send("heartbeat", sessions[i], lease=job["lease"])["active"]
        )
        with self.assertRaises(Problem):
            self.perform_stage(job, sessions[i])
        self.perform_stage(self.poll())
        self.assertIsNone(self.poll())
        self.assertEqual(self.request("budget")["used"], 2)
        self.assertEqual(self.request("budget")["running"], 0)

    def test_expiry_and_reduced_plan(self):
        import time

        start = time.time()
        self.request("objectives", GOAL)
        stale = self.poll()
        with patch("objectives.time.time", return_value=start + 35):
            fresh = self.poll()
            self.assertEqual(fresh["max_steps"], 2)
            self.assertNotEqual(stale["lease"], fresh["lease"])
            with self.assertRaises(Problem):
                self.perform_stage(stale)
            for _ in range(3):
                self.perform_stage(fresh)
                fresh = self.poll()
            self.perform_stage(self.poll(self.peer, "Audit"), self.peer, "Audit")
            self.assertEqual(
                self.request("objectives")[0]["verification"]["verdict"], "supported"
            )

    def test_once_and_auth(self):
        payload = dict(GOAL, request_key="test")
        row = self.request("objectives", payload)
        self.assertEqual(self.request("objectives", payload), row)
        for route, body, who in [
            ("objectives", dict(payload, objective="Another"), "PI"),
            ("objectives", payload, "Lab"),
            ("objectives/1/cancel", {}, "Other"),
            ("budget", dict(daily_limit=10, concurrency=2), "Lab"),
            ("objectives", dict(GOAL, budget=4), "PI"),
            ("objectives", dict(GOAL, model="any"), "PI"),
            ("objectives", dict(GOAL, timeout=15, literature_query="search"), "PI"),
        ]:
            with self.assertRaises(Problem):
                self.request(route, body, who)
        self.assertEqual(len(self.request("objectives")), 1)

    def test_budget_exhaustion_and_revocation(self):
        self.request("objectives", dict(GOAL, budget=3, max_steps=1))
        self.poll()
        revoke(self.path, 2)
        self.assertEqual(self.request("budget")["running"], 0)
        self.assertEqual(self.request("objectives")[0]["status"], "blocked")
        self.assertEqual(self.request("workers")[0]["name"], "Audit")

    def test_invalid_result_and_replay(self):
        self.request("objectives", GOAL)
        job = self.poll()
        with self.assertRaises(Problem):
            self.send("submit", self.research, lease=job["lease"], output={"steps": []})
        self.perform_stage(job)
        with self.assertRaises(Problem):
            self.perform_stage(job)
        self.assertEqual(self.request("objectives")[0]["used"], 1)

    def test_explicit_verification_model(self):
        def connect(who, model):
            return self.request(
                "workers/register",
                dict(
                    name=who,
                    model=model,
                    harness="custom",
                    stages=["plan", "execute", "verify"],
                ),
                who,
            )

        analyst = connect("Lab", "study-model")
        verify = connect("Audit", "audit-model")
        same = connect("Audit", "study-model")
        self.request(
            "objectives", dict(GOAL, model="study-model", verifier_model="audit-model")
        )
        self.assertIsNone(self.poll(verify, "Audit"))
        for step in range(4):
            job = self.poll(analyst)
            self.perform_stage(job, analyst)
        self.assertIsNone(self.poll(same, "Audit"))
        task = self.poll(verify, "Audit")
        self.assertEqual(task["model"], "audit-model")
        self.perform_stage(task, verify, "Audit")
        self.assertEqual(
            self.request("objectives")[0]["verification"]["verdict"], "supported"
        )
