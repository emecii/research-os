"""Cross-account handoff and acceptance checks with real personal credentials."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from lab_access import Problem, initialize, issue, revoke, rotate_member
from server import tasks


def uid():
    return str(uuid4())


class DelegationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "lab.db"
        self.prof = issue(self.db, "lab", "Professor", "lead")
        self.student = issue(self.db, "lab", "Student", "researcher")
        self.peer = issue(self.db, "lab", "Student", "researcher")
        self.foreign = issue(self.db, "other", "Student", "lead")
        self.worker = issue(self.db, "lab", "Agent", "worker")
        self.sid = self.call(self.student)["me"]["id"]
        self.pid = self.call(self.peer)["me"]["id"]
        self.owner = self.call(self.prof)["me"]["id"]
        self.task = dict(id=uid(), title="Independently review", description="Check counts",
                         context="Initial review only", criteria=["Show denominators"],
                         provider="claude", budget=5, assignee=self.sid, dependsOn=[])
        self.key = self.task["id"]
        self.returned = dict(findings="Two errors fewer", evidence="Review of 12 steps",
                             artifacts=["https://example.org/report"])
        self.claim = dict(provider="claude", requestId=uid())

    def call(self, token, data=None, action="", key=None):
        route = "/api/delegations"
        if action or key:
            route += "/" + (key or self.key)
            if action:
                route += "/" + action
        return tasks(self.db, route, data, "Bearer " + token, True)

    def rejected(self, code, *args, **kwargs):
        with self.assertRaises(Problem) as error:
            self.call(*args, **kwargs)
        self.assertEqual(error.exception.status, code)

    def test_private_identity_and_ownership(self):
        self.assertCountEqual([x["id"] for x in self.call(self.prof)["members"]],
                              [self.owner, self.sid, self.pid])
        self.rejected(403, self.worker)
        self.rejected(403, self.worker, self.task)
        self.rejected(401, self.call_dashboard())
        self.rejected(400, self.prof, dict(self.task, assignee=self.call(self.foreign)["me"]["id"]))
        self.rejected(400, self.prof, dict(self.task, assignee=self.owner))
        self.rejected(400, self.prof, dict(self.task, creator=self.owner))
        local = self.db.with_name("local.db")
        initialize(local, False)
        with self.assertRaises(Problem) as fail:
            tasks(local, "/api/delegations")
        self.assertEqual(fail.exception.status, 403)
        self.call(self.prof, self.task)
        for token in self.peer, self.foreign:
            self.assertEqual(self.call(token)["tasks"], [])
            self.rejected(404, token, key=self.key)
            self.rejected(404, token, self.claim, "claim")
        self.rejected(403, self.prof, self.claim, "claim")
        self.rejected(409, self.student, dict(provider="codex"), "claim")
        self.assertEqual(self.call(self.student, self.claim, "claim")["owner"], self.sid)
        self.rejected(403, self.prof, self.returned, "submit")
        self.rejected(403, self.student, {}, "cancel")
        self.call(self.student, self.returned, "submit")
        self.rejected(403, self.student, {}, "accept")
        self.rejected(404, self.peer, {}, "accept")
        self.assertEqual(self.call(self.prof, {}, "accept")["status"], "accepted")

    def call_dashboard(self):
        return tasks(self.db, "/api/dashboard/login", {}, "Bearer " + self.prof, True)["token"]

    def test_revision_roundtrip_idempotency_and_history(self):
        row = self.call(self.prof, self.task)
        self.assertEqual(row, self.call(self.prof, self.task))
        self.rejected(409, self.prof, dict(self.task, title="other"))
        self.rejected(409, self.peer, self.task)
        running = self.call(self.student, self.claim, "claim")
        self.assertEqual(running["revision"], self.call(self.student, self.claim, "claim")["revision"])
        self.rejected(409, self.student, dict(requestId=self.claim["requestId"]), "pause")
        self.rejected(400, self.student, {}, "progress")
        self.call(self.student, dict(message="Scoring"), "progress")
        for url in ("file:///private.txt", "https://u:p@example.org", "javascript:alert(1)"):
            self.rejected(400, self.student, dict(self.returned, artifacts=[url]), "submit")
        self.rejected(400, self.student, dict(self.returned, evidence="  "), "submit")
        first = self.call(self.student, self.returned, "submit")
        self.assertEqual(first["status"], "review")
        self.rejected(400, self.prof, {}, "changes")
        self.assertEqual(self.call(self.prof, dict(message="Show work"), "changes")["status"], "running")
        self.rejected(409, self.student, {}, "release")
        second = self.call(self.student, dict(self.returned, evidence="9/12 to 7/12"), "submit")
        self.rejected(409, self.prof, dict(revision=first["revision"]), "accept")
        accept = dict(revision=second["revision"], requestId=uid())
        approved = self.call(self.prof, accept, "accept")
        self.assertEqual(approved, self.call(self.prof, accept, "accept"))
        self.assertEqual(self.call(self.prof, self.task), approved)
        self.assertEqual([r["evidence"] for r in approved["submissions"]],
                         ["Review of 12 steps", "9/12 to 7/12"])
        self.assertEqual(len(set(r["sha256"] for r in approved["submissions"])), 2)
        self.rejected(409, self.prof, {}, "cancel")

    def test_atomic_plan_unblocks_without_private_data_leak(self):
        child = dict(self.task, id=uid(), dependsOn=[self.key])
        peer_task = dict(child, id=uid(), assignee=self.pid)
        plan = dict(tasks=[child, peer_task, self.task])
        self.assertEqual([t["status"] for t in self.call(self.prof, plan)["tasks"]],
                         ["blocked", "blocked", "open"])
        self.assertEqual(len(self.call(self.prof, plan)["tasks"]), 3)
        self.rejected(409, self.student, self.claim, "claim", child["id"])
        self.call(self.student, self.claim, "claim")
        self.call(self.student, self.returned, "submit")
        self.assertEqual(self.call(self.student, key=child["id"])["status"], "blocked")
        self.call(self.prof, {}, "accept")
        unlocked = self.call(self.student, key=child["id"])
        self.assertEqual(unlocked["status"], "open")
        self.assertEqual(unlocked["events"][-1]["action"], "unblock")
        self.assertEqual(unlocked["inputs"][0]["findings"], self.returned["findings"])
        other = self.call(self.peer, key=peer_task["id"])
        self.assertEqual(other["status"], "open")
        self.assertEqual(other["inputs"], [])
        self.assertNotIn(self.returned["findings"], str(self.call(self.peer)))

    def test_batch_rollback_and_invalid_fields(self):
        second = dict(self.task, id=uid(), dependsOn=[self.key])
        cycle = dict(self.task, dependsOn=[second["id"]])
        self.rejected(400, self.prof, dict(tasks=[second, cycle]))
        self.rejected(404, self.prof, dict(tasks=[self.task, dict(second, dependsOn=[uid()])]))
        self.rejected(400, self.prof, dict(tasks=[self.task, self.task]))
        for bad in (dict(budget=True), dict(budget=0), dict(budget=1441), dict(criteria=[]),
                    dict(provider="unknown"), dict(assignee=True), dict(context="x"*64001),
                    dict(dependsOn=[self.key]), dict(description=""), dict(id="abc")):
            self.rejected(400, self.prof, dict(self.task, **bad))
        self.assertEqual(self.call(self.prof)["tasks"], [])

    def test_cloud_agent_route_is_explicit_and_provider_bound(self):
        agent = dict(self.task, assignee=None, target="agent")
        self.rejected(400, self.prof, dict(self.task, target="agent"))
        self.rejected(400, self.prof, dict(agent, target="local"))
        self.assertEqual(self.call(self.prof, agent)["target"], "agent")
        self.rejected(409, self.prof, dict(agent, target="member"))
        claim = dict(self.claim, target="agent")
        self.rejected(409, self.student, self.claim, "claim")
        self.rejected(403, self.prof, claim, "claim")
        self.rejected(403, self.worker, claim, "claim")
        self.rejected(404, self.foreign, claim, "claim")
        self.rejected(409, self.student, dict(claim, provider="codex"), "claim")
        self.assertEqual(self.call(self.student, claim, "claim")["owner"], self.sid)
        self.rejected(404, self.peer, claim, "claim")
        self.call(self.student, self.returned, "submit")
        self.assertEqual(self.call(self.prof, {}, "accept")["status"], "accepted")
        person = dict(self.task, id=uid())
        first = self.call(self.prof, person)
        self.assertEqual(first["target"], "member")
        self.assertEqual(first, self.call(self.prof, dict(person, target="member")))
        self.rejected(409, self.student, dict(claim, requestId=uid()), "claim", person["id"])

    def test_racing_claims_preserve_one_owner(self):
        self.call(self.prof, dict(self.task, assignee=None))
        def claim(token):
            try:
                return self.call(token, self.claim, "claim")["owner"]
            except Problem as error:
                self.assertEqual(error.status, 404)
        with ThreadPoolExecutor(2) as pool:
            owners = list(pool.map(claim, (self.student, self.peer)))
        self.assertEqual(owners.count(None), 1)
        actual = self.call(self.prof, key=self.key)["owner"]
        self.assertIn(actual, owners)
        winner = self.student if actual == self.sid else self.peer
        private = "private progress visible only to original parties"
        self.call(winner, dict(message=private), "progress")
        self.assertEqual(self.call(winner, {}, "release")["status"], "open")
        next_member = self.peer if winner == self.student else self.student
        self.assertNotIn(private, str(self.call(next_member)))
        self.assertIn(private, str(self.call(self.prof)))
        self.assertEqual(self.call(self.prof, {}, "cancel")["status"], "cancelled")
        self.rejected(404, self.student, key=self.key)

    def test_cancelled_prerequisite_closes_only_dependent_work(self):
        second = dict(self.task, id=uid(), dependsOn=[self.key])
        third = dict(self.task, id=uid(), dependsOn=[second["id"]])
        independent = dict(self.task, id=uid())
        self.call(self.prof, dict(tasks=[independent, third, second, self.task]))
        self.call(self.prof, {}, "cancel")
        for task in (self.task, second, third):
            self.assertEqual(self.call(self.student, key=task["id"])["status"], "cancelled")
        self.assertEqual(self.call(self.student, key=independent["id"])["status"], "open")
        self.rejected(409, self.prof, dict(second, id=uid()))

    def test_budget_pauses_and_survives_credential_rotation(self):
        self.call(self.prof, self.task)
        start = time.time()
        with patch("delegations.time.time", return_value=start):
            row = self.call(self.student, self.claim, "claim")
            self.assertEqual(row["remainingSeconds"], 300)
            self.assertIsNotNone(row["deadline"])
        student = rotate_member(self.db, self.sid)
        self.rejected(401, self.student)
        with patch("delegations.time.time", return_value=start+60):
            row = self.call(student, {}, "pause")
            self.assertEqual(row["remainingSeconds"], 240)
            self.assertIsNone(row["deadline"])
        with patch("delegations.time.time", return_value=start+600):
            self.assertEqual(self.call(student, {}, "resume")["remainingSeconds"], 240)
        with patch("delegations.time.time", return_value=start+850):
            row = self.call(student, key=self.key)
            self.assertEqual((row["status"], row["remainingSeconds"]), ("paused", 0))
            self.rejected(409, student, {}, "resume")
            self.rejected(409, student, dict(message="running"), "progress")
            self.assertEqual(self.call(student, self.returned, "submit")["status"], "review")
        revoke(self.db, self.sid)
        self.rejected(401, student)


if __name__ == "__main__":
    unittest.main()
