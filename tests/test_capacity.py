"""Only aggregate opt-in capacity should cross the private handoff boundary."""

import json
import tempfile
import time
import unittest
from unittest.mock import patch

import capacity
from lab_access import Problem, issue, revoke
from server import tasks


PROFILE = dict(enabled=True, slots=2, harnesses=["codex", "claude"], skills=["Python"],
               cpu_cores=4, memory_mib=8192)


class Capacity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = folder.name + "/lab.db"
        self.keys = {
            name: "Bearer " + issue(self.db, project, name, role)
            for project, name, role in (
                ("lab", "Lead", "lead"), ("lab", "Student", "researcher"),
                ("lab", "Peer", "researcher"), ("lab", "Runner", "worker"),
                ("other", "Outsider", "researcher"),
            )
        }

    def request(self, as_user, data=None, route="capacity"):
        return tasks(self.db, "/api/" + route, data, self.keys[as_user], True)

    def test_opt_in_ttl_deletion_and_visibility(self):
        self.assertFalse(self.request("Student")["mine"]["enabled"])
        self.assertEqual(self.request("Lead")["contributors"], [])
        mine = self.request("Student", PROFILE)["mine"]
        self.assertEqual(mine["available"], 2)
        self.assertEqual(self.request("Lead")["contributors"], [mine])
        self.assertEqual(self.request("Student")["contributors"], [])
        self.assertEqual(self.request("Outsider")["contributors"], [])
        self.request("Student", {"enabled": False})
        self.assertEqual(self.request("Lead")["contributors"], [])
        self.request("Student", PROFILE)
        with patch("capacity.time.time", return_value=time.time() + capacity.LIFETIME + 1):
            self.assertEqual(self.request("Lead")["contributors"], [])
        self.assertFalse(self.request("Student")["mine"]["enabled"])
        self.request("Student", PROFILE)
        revoke(self.db, mine["id"])
        self.assertEqual(self.request("Lead")["contributors"], [])

    def test_worker_excluded_and_reject_invalid_preferences(self):
        for data in (None, PROFILE):
            with self.assertRaises(Problem) as err:
                self.request("Runner", data)
            self.assertEqual(err.exception.status, 403)
        for bad in ({"id": 1}, {"enabled": 1}, {"enabled": False}, {"slots": True},
                    {"slots": 0}, {"slots": 13}, {"memory_mib": -1}, {"cpu_cores": 3.2},
                    {"harnesses": ["unknown"]}, {"harnesses": ["claude", "claude"]},
                    {"skills": ["A", "a"]}, {"skills": ["\0"]}, {"skills": [" "]}):
            with self.subTest(bad=bad), self.assertRaises(Problem) as err:
                self.request("Student", dict(PROFILE, **bad))
            self.assertEqual(err.exception.status, 400)
        self.assertEqual(self.request("Lead")["contributors"], [])

    def test_load_counts_private_assignments_and_open_pickup_once(self):
        person = self.request("Student", PROFILE)["mine"]
        source = self.request("Lead", dict(title="Hidden study", harness="codex",
                             model="demo", prompt="Private matter"), "sessions")
        self.request("Lead", {}, f"sessions/{source['id']}/stop")
        item = dict(message_id=1, title="Secret", brief="Classified",
                    criteria="Proof", assignee_id=person["id"])
        ids = self.request("Lead", dict(
            session_id=source["id"], request_key="abc",
            tasks=[item, dict(item, title="Open", assignee_id="project")]),
            "handoffs/delegate")
        def free():
            response = self.request("Peer")
            for private in ("Secret", "Private matter", "Hidden study", "Classified", "Proof"):
                self.assertNotIn(private, json.dumps(response))
            return response["contributors"][0]["available"]

        self.assertEqual(free(), 1)
        direct, shared = [f"handoffs/{i}" for i in ids]
        agent = dict(harness="claude", model="sonnet")
        sid = self.request("Student", agent, direct + "/continue")["id"]
        self.assertEqual(free(), 1)
        self.request("Student", agent, shared + "/continue")
        self.assertEqual(free(), 0)
        for verdict in ("revise", "accept"):
            task = self.request("Student", dict(session_id=sid, summary="Proof"),
                                direct + "/submit")
            self.assertEqual(free(), 0)
            self.request("Lead", dict(contribution_id=task["contributions"][-1]["id"],
                         decision=verdict, note="Check"), direct + "/review")
            self.assertEqual(free(), 1 if verdict == "accept" else 0)
