import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from lab_access import Problem, issue, transaction
from reasoning import perform
from server import tasks


class ContributionPolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.tokens = {
            name: "Bearer " + issue(self.path, lab, name, role)
            for name, lab, role in (
                ("pi", "alpha", "lead"),
                ("author", "alpha", "worker"),
                ("peer", "alpha", "researcher"),
                ("other", "beta", "lead"),
            )
        }
        self.worker = self.register()

    def call(self, route, data=None, who="author"):
        return tasks(self.path, "/api/" + route, data, self.tokens[who], True)

    def register(self, who="author"):
        return self.call(
            "workers/register",
            {
                "name": who,
                "harness": "cpu",
                "model": "cpu",
                "stages": ["plan", "execute", "verify"],
            },
            who,
        )

    def queue(self):
        self.call(
            "objectives",
            {
                "objective": "Compare baseline and candidate means.",
                "context": "Baseline: 1,2,3\nCandidate: 4,5,6",
            },
            "pi",
        )

    def poll(self, session, who="author"):
        return self.call("workers/poll", session, who)["job"]

    def policy(self, **data):
        return self.call("workers/policy", data or None)

    def test_stale_save_cannot_undo_pause(self):
        self.policy(paused=True, daily_limit=3)
        with self.assertRaises(Problem) as err:
            self.policy(paused=False, daily_limit=6,
                        expected={"paused": False, "daily_limit": 3})
        self.assertEqual(err.exception.status, 409)
        self.assertTrue(self.policy()["paused"])
        self.assertEqual(self.policy()["daily_limit"], 3)

    def test_validation_and_isolation(self):
        original = self.policy()
        self.assertEqual(
            original,
            {"day": original["day"], "paused": False, "daily_limit": None, "used": 0},
        )
        for invalid in (
            {"paused": True},
            {"paused": 1, "daily_limit": None},
            {"paused": False, "daily_limit": 1, "actor_id": 4},
            {"paused": False, "daily_limit": 1, "used": 0},
            *(
                {"paused": False, "daily_limit": v}
                for v in (0, -1, True, 1.2, "1", 10001)
            ),
        ):
            with self.assertRaises(Problem) as error:
                self.policy(**invalid)
            self.assertEqual(error.exception.status, 400)
        self.assertEqual(self.policy(), original)
        self.policy(paused=True, daily_limit=10000)
        for who in ("pi", "peer", "other"):
            self.assertEqual(self.call("workers/policy", who=who), original)
        self.assertEqual(self.call("workers", who="other"), [])

    def test_pause_allows_running_lease_to_finish_then_fallback(self):
        self.queue()
        job = self.poll(self.worker)
        lease = dict(self.worker, lease=job["lease"])
        self.policy(paused=True, daily_limit=None)
        self.assertTrue(self.call("workers/heartbeat", lease)["active"])
        worker = self.call("workers")[0]
        self.assertEqual(
            (worker["status"], worker["paused"], worker["daily_used"]),
            ("busy", True, 1),
        )
        self.call("workers/submit", dict(lease, output=perform(job, "cpu", "cpu", 15)))
        self.assertIsNone(self.poll(self.register()))
        peer = self.register("peer")
        self.assertEqual(self.poll(peer, "peer")["stage"], "execute")
        self.queue()
        self.policy(paused=False, daily_limit=1)
        self.assertIsNone(self.poll(self.worker))
        self.policy(paused=False, daily_limit=None)
        self.assertEqual(self.poll(self.worker)["stage"], "plan")
        self.assertEqual(self.policy()["used"], 2)

    def test_exhausted_author_does_not_block_another_worker(self):
        self.queue()
        job = self.poll(self.worker)
        self.call(
            "workers/submit",
            dict(
                self.worker, lease=job["lease"], output=perform(job, "cpu", "cpu", 15)
            ),
        )
        peer = self.register("peer")
        self.assertIsNone(self.poll(peer, "peer"))
        self.policy(paused=False, daily_limit=1)
        self.assertEqual(self.poll(peer, "peer")["stage"], "execute")

    def test_one_allowance_across_concurrent_registrations(self):
        self.policy(paused=False, daily_limit=1)
        self.queue()
        self.queue()
        sessions = [self.register() for _ in range(5)]
        with ThreadPoolExecutor(5) as pool:
            jobs = list(pool.map(self.poll, sessions))
        self.assertEqual(sum(job is not None for job in jobs), 1)
        self.assertEqual(self.call("budget")["used"], 1)
        self.assertTrue(
            all(w["daily_used"] == w["daily_limit"] == 1 for w in self.call("workers"))
        )
        self.assertIsNone(self.poll(self.register()))

    def test_upgrade_retry_and_utc_reset(self):
        self.queue()
        job = self.poll(self.worker)
        self.call("workers/fail", dict(self.worker, lease=job["lease"]))
        # Simulate an existing board upgraded after a failed attempt.
        with transaction(self.path) as db:
            db.execute("DROP TABLE contribution_policy")
        self.assertEqual(self.policy(paused=False, daily_limit=2)["used"], 1)
        retry = self.poll(self.worker)
        self.assertEqual(retry["stage"], "plan")
        self.call("workers/fail", dict(self.worker, lease=retry["lease"]))
        self.assertEqual(self.policy()["used"], 2)
        self.assertIsNone(self.poll(self.worker))
        midnight = (int(time.time()) // 86400 + 1) * 86400
        with patch("objectives.time.time", return_value=midnight):
            self.assertEqual(self.call("workers")[0]["daily_used"], 0)
            self.assertEqual(self.policy()["daily_limit"], 2)
            self.assertEqual(self.poll(self.worker)["stage"], "plan")
            self.assertEqual(self.policy()["used"], 1)

    def test_scoped_agent_controls_only_its_own_allowance(self):
        reg = {"name": "paired", "harness": "cpu", "model": "cpu", "stages": ["plan"]}
        token = self.call("agent-keys", reg, "pi")["token"]
        self.tokens["paired"] = "Bearer " + token
        self.call("workers/policy", {"paused": True, "daily_limit": 1}, "paired")
        self.assertFalse(self.call("workers/policy", who="pi")["paused"])
        self.assertTrue(self.call("workers/policy", who="paired")["paused"])
        self.queue()
        session = self.call("workers/register", reg, "paired")
        self.assertIsNone(self.poll(session, "paired"))
        self.call("workers/policy", {"paused": False, "daily_limit": 1}, "paired")
        self.assertEqual(self.poll(session, "paired")["stage"], "plan")
        self.assertEqual(self.call("workers/policy", who="paired")["used"], 1)
        self.assertEqual(self.call("workers/policy", who="pi")["used"], 0)
