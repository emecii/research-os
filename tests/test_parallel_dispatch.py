"""Shared-board scheduling invariants for concurrent objective stages."""

import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from lab_access import Problem, issue, revoke, transaction
from server import tasks


GOAL = dict(
    objective="Compare average latency and sensitivity to outliers.",
    context="Baseline: 4,5,6\nCandidate: 1,2,20",
    parallel=True,
    model="cpu",
    max_steps=3,
    budget=6,
)


def plan(dependencies):
    return dict(
        steps=[
            dict(title=f"Stage {i}", instruction=f"Evaluate hypothesis number {i}.")
            for i in range(len(dependencies))
        ],
        dependencies=dependencies,
    )


def result(job):
    return dict(summary=f"Result {job['index']}", evidence=f"Evidence {job['index']}")


class ParallelDispatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "board.db"
        self.tokens = {"PI": issue(self.path, "lab", "PI", "lead")}
        self.sessions = {}
        for name, stage in (("P", "plan"), ("A", "execute"), ("B", "execute"),
                            ("C", "execute"), ("V", "verify")):
            self.register(name, [stage])

    def call(self, route, data=None, who="PI"):
        return tasks(self.path, "/api/" + route, data, "Bearer " + self.tokens[who], True)

    def register(self, name, stages, lab="lab", capable=True):
        if name not in self.tokens:
            self.tokens[name] = issue(self.path, lab, name, "worker")
        spec = dict(name=name, harness="cpu", model="cpu", stages=stages)
        if capable:
            spec["parallel_capable"] = True
        self.sessions[name] = self.call("workers/register", spec, name)

    def send(self, who, action, **data):
        return self.call("workers/" + action, {**self.sessions[who], **data}, who)

    def poll(self, who):
        return self.send(who, "poll")["job"]

    def submit(self, who, job, output=None):
        return self.send(who, "submit", lease=job["lease"], output=output or result(job))

    def start(self, deps, budget=None):
        n = len(deps)
        row = self.call("objectives", dict(GOAL, max_steps=n, budget=budget or n + 3))
        job = self.poll("P")
        self.assertTrue(job["parallel"])
        self.submit("P", job, plan(deps))
        return row["id"]

    def row(self):
        return self.call("objectives")[0]

    def test_dependency_routing_and_ordered_join(self):
        # Independent A and B. C needs B, D needs both A and C.
        deps = [[], [], [1], [0, 2]]
        oid = self.start(deps)
        # The longer downstream chain wins despite appearing later in the plan.
        b, a = self.poll("B"), self.poll("A")
        self.assertEqual([b["index"], a["index"]], [1, 0])
        self.assertIsNone(self.poll("C"))
        self.assertIsNone(self.poll("V"))
        self.submit("B", b)
        row = self.row()
        self.assertEqual(row["step_results"], [None, result(b), None, None])
        self.assertEqual(row["results"], [])
        graph = self.call("knowledge")
        nodes = {n["id"]: n for n in graph["nodes"]}
        prefix = f"objective:{oid}"
        self.assertNotIn(f"{prefix}:finding:1", nodes)
        finding = nodes[f"{prefix}:finding:2"]
        self.assertEqual(finding["author"], "B")
        self.assertEqual(finding["worker_id"], self.sessions["B"]["id"])
        self.assertEqual(finding["title"], result(b)["summary"])
        self.assertIn(
            (f"{prefix}:step:3", "depends_on", f"{prefix}:step:2"),
            {(e["source"], e["kind"], e["target"]) for e in graph["edges"]},
        )
        c = self.poll("C")
        self.assertEqual(c["dependencies"], deps)
        self.assertEqual(c["results"], [result(b)])
        self.assertEqual(c["index"], 2)
        self.submit("C", c)
        self.assertIsNone(self.poll("B"))
        self.submit("A", a)
        d = self.poll("B")
        self.assertEqual(d["index"], 3)
        self.assertEqual(d["results"], [result(a), result(c)])
        self.assertIsNone(self.poll("V"))
        self.submit("B", d)
        for contributor in ("P", "A", "B", "C"):
            self.register(contributor, ["verify"])
            self.assertIsNone(self.poll(contributor))
        check = self.poll("V")
        self.assertEqual(check["results"], list(map(result, (a, b, c, d))))
        self.assertNotIn("lease", json.dumps(self.row()))

    def test_preserve_last_verifier_when_only_fresh_executors_are_available(self):
        self.start([[], []])
        self.register("D", ["execute", "verify"])
        self.call("workers/policy", dict(paused=True, daily_limit=None), "V")
        # The planner has no execution role. D must still leave both tasks for A and B.
        self.assertIsNone(self.poll("D"))
        a, b = self.poll("A"), self.poll("B")
        self.submit("B", b)
        self.submit("A", a)
        self.assertEqual(self.poll("D")["stage"], "verify")

    def test_preserve_last_generalist_unless_an_independent_verifier_is_online(self):
        self.start([[], [], []])
        self.register("D", ["execute", "verify"])
        self.call("workers/policy", dict(paused=True, daily_limit=None), "V")
        self.assertIsNotNone(self.poll("A"))
        self.assertIsNone(self.poll("D"))
        self.call("workers/policy", dict(paused=False, daily_limit=None), "V")
        self.assertIsNotNone(self.poll("D"))
        self.assertEqual(self.call("budget")["running"], 2)

    def test_racing_claims_budget_and_cancellation(self):
        self.call("budget", dict(concurrency=2, daily_limit=10))
        oid = self.start([[], [], []])
        with ThreadPoolExecutor(6) as pool:
            names = ["A", "B", "C"] * 2
            jobs = list(pool.map(self.poll, names))
        live = [(n, j) for n, j in zip(names, jobs) if j]
        self.assertEqual(len(live), 2)
        self.assertEqual(len({n for n, _ in live}), 2)
        self.assertEqual(len({j["index"] for _, j in live}), 2)
        self.assertEqual(len(self.row()["active_jobs"]), 2)
        self.assertEqual(self.call("budget")["running"], 2)
        self.assertEqual(self.call("budget")["used"], 3)
        self.assertEqual(self.call("workers/usage")["running"], 2)
        self.call(f"objectives/{oid}/cancel", {})
        self.assertEqual(self.call("budget")["running"], 0)
        self.assertEqual(self.call("workers/usage")["stopped"], 2)
        self.assertEqual(self.row()["active_jobs"], [])
        for who, job in live:
            self.assertFalse(self.send(who, "heartbeat", lease=job["lease"])["active"])
            with self.assertRaises(Problem) as stale:
                self.submit(who, job)
            self.assertEqual(stale.exception.status, 409)

    def test_expired_lease_leaves_heartbeating_sibling_intact(self):
        with patch("objectives.time.time", return_value=time.time() // 86400 * 86400 + 3600) as clock:
            self.start([[], []])
            a, b = self.poll("A"), self.poll("B")
            clock.return_value += 20
            self.assertTrue(self.send("B", "heartbeat", lease=b["lease"])["active"])
            clock.return_value += 15
            fresh = self.poll("C")
            self.assertEqual(fresh["index"], a["index"])
            self.assertNotEqual(fresh["lease"], a["lease"])
            self.assertFalse(self.send("A", "heartbeat", lease=a["lease"])["active"])
            with self.assertRaises(Problem):
                self.submit("A", a)
            self.submit("B", b)
            self.submit("C", fresh)
            self.assertEqual(self.poll("V")["results"], [result(a), result(b)])
            usage = self.call("workers/usage")
            self.assertEqual((usage["failed"], usage["running"]), (1, 1))

    def test_failure_with_no_retry_budget_releases_all_leases(self):
        self.start([[], []], budget=4)
        a, b = self.poll("A"), self.poll("B")
        self.send("A", "fail", lease=a["lease"])
        self.assertEqual(self.row()["status"], "blocked")
        self.assertFalse(self.send("B", "heartbeat", lease=b["lease"])["active"])
        self.assertEqual(self.call("budget")["running"], 0)
        self.assertIsNone(self.poll("C"))
        self.assertIsNone(self.poll("V"))

    def test_credential_revocation_requeues_only_its_step(self):
        self.start([[], []])
        a, b = self.poll("A"), self.poll("B")
        owner = next(x["actor_id"] for x in self.call("workers") if x["name"] == "A")
        revoke(self.path, owner)
        fresh = self.poll("C")
        self.assertEqual(fresh["index"], a["index"])
        self.submit("C", fresh)
        self.submit("B", b)
        self.assertEqual(self.row()["status"], "verifying")

    def test_legacy_workers_scope_and_personal_limits(self):
        self.register("old", ["plan", "execute"], capable=False)
        self.register("foreign", ["execute"], lab="other")
        self.call("objectives", GOAL)
        self.assertIsNone(self.poll("old"))
        self.submit("P", self.poll("P"), plan([[], [], []]))
        self.assertIsNone(self.poll("old"))
        self.assertIsNone(self.poll("foreign"))
        self.call("workers/policy", dict(paused=False, daily_limit=1), "A")
        a, b = self.poll("A"), self.poll("B")
        with self.assertRaises(Problem):
            self.submit("A", b)
        self.submit("A", a)
        self.assertIsNone(self.poll("A"))
        self.register("A", ["execute"])
        self.assertIsNone(self.poll("A"))
        c = self.poll("C")
        self.assertNotIn(c["index"], [a["index"], b["index"]])
        self.submit("C", c)
        self.submit("B", b)
        self.assertEqual(self.row()["used"], 4)
        self.assertEqual(self.call("workers/usage", who="foreign")["started"], 0)

    def test_upgrade_preserves_live_sequential_lease(self):
        original = self.call("objectives", dict(GOAL, parallel=False))
        job = self.poll("P")
        with transaction(self.path) as db:
            db.execute("ALTER TABLE dispatches RENAME TO upgraded")
            db.execute("""CREATE TABLE dispatches(
                objective INTEGER PRIMARY KEY, project TEXT NOT NULL, worker INTEGER UNIQUE,
                owner INTEGER, secret BLOB, expires REAL, deadline REAL)""")
            db.execute("""INSERT INTO dispatches
                SELECT objective,project,worker,owner,secret,expires,deadline FROM upgraded""")
            db.execute("DROP TABLE upgraded")
            db.execute("""UPDATE objectives
                SET body=json_remove(body, '$.parallel', '$.active_jobs')
                WHERE id=?""", (original["id"],))
        self.assertTrue(self.send("P", "heartbeat", lease=job["lease"])["active"])
        self.submit("P", job, {"steps": plan([[], []])["steps"]})
        first = self.poll("A")
        self.assertIsNone(self.poll("B"))
        self.submit("A", first)
        self.assertEqual(self.poll("B")["results"], [result(first)])

    def test_simultaneous_expiry_closes_exhausted_objective_once(self):
        with patch("objectives.time.time", return_value=time.time() // 86400 * 86400 + 3600) as clock:
            self.start([[], []], budget=4)
            self.poll("A")
            self.poll("B")
            clock.return_value += 31
            self.assertEqual(self.row()["status"], "blocked")
            self.assertEqual(self.call("budget")["running"], 0)
            self.assertEqual(self.call("workers/usage")["started"], 3)
            self.assertEqual(self.row()["active_jobs"], [])

    def test_bad_plan_is_retryable_and_idempotency_covers_mode(self):
        body = dict(GOAL, request_key="study")
        row = self.call("objectives", body)
        self.assertEqual(self.call("objectives", body), row)
        with self.assertRaises(Problem) as conflict:
            self.call("objectives", dict(body, parallel=False))
        self.assertEqual(conflict.exception.status, 409)
        job = self.poll("P")
        for bad in ([[], [1]], [[1], [0]], [[], [0, 0]], [[], [False]]):
            with self.assertRaises(Problem) as invalid:
                self.submit("P", job, plan(bad))
            self.assertEqual(invalid.exception.status, 400)
        self.assertIsNone(self.poll("A"))
        self.submit("P", job, plan([[], [0]]))
        self.assertEqual(self.poll("A")["index"], 0)
        self.assertIsNone(self.poll("B"))
