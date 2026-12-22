import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness_store import RESOURCE_DEFAULTS, is_active, resolve
from lab_access import Problem, authorized, issue
from server import tasks

MANIFEST = {
    "title": "Queue latency",
    "slug": "queue-latency",
    "version": "1.0.0",
    "description": "Compare two synthetic groups for outlier sensitivity.",
    "objective": "Does the average latency difference survive removing outliers?",
    "context": "Baseline: 4, 5, 6\nCandidate: 1, 2, 20",
    "model": "cpu",
    "literature_query": "",
    "max_steps": 3,
    "budget": 6,
    "timeout": 90,
}


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "lab.db"
        self.tokens = {
            name: "Bearer " + issue(self.db, project, name, role)
            for name, role, project in [
                ("Lead", "lead", "alpha"),
                ("Author", "researcher", "alpha"),
                ("Peer", "researcher", "alpha"),
                ("Worker", "worker", "alpha"),
                ("Other", "lead", "beta"),
            ]
        }

    def call(self, route="harnesses", data=None, who="Lead"):
        return tasks(
            self.db, "/api/" + route, data, authorization=self.tokens[who], shared=True
        )

    def act(self, row, action, who="Lead"):
        return self.call(f"harnesses/{row['id']}/{action}", {}, who)

    def publish(self, **changes):
        return self.call("harnesses", {**MANIFEST, **changes}, "Author")

    def approve(self, **changes):
        row = self.publish(**changes)
        self.act(row, "evaluate", "Author")
        return self.act(row, "approve")

    def test_builtin_integrity_and_personal_install(self):
        items = self.call()
        self.assertGreaterEqual(len(items), 3)
        self.assertTrue(
            all(
                r["builtin"] and r["status"] == "approved" and not r["installed"]
                for r in items
            )
        )
        self.assertTrue(all(r["evaluation"]["verdict"] == "supported" for r in items))
        row = self.act(items[0], "install", "Peer")
        self.assertTrue(row["installed"])
        with authorized(self.db, self.tokens["Peer"]) as (db, actor):
            self.assertEqual(resolve(db, actor, row["id"]), row)
            self.assertFalse(is_active(db, "beta", row["id"], row["digest"]))
            self.assertTrue(is_active(db, "alpha", row["id"], row["digest"]))
            db.execute("UPDATE harnesses SET manifest='{}' WHERE id=?", (row["id"],))
            self.assertFalse(is_active(db, "alpha", row["id"], row["digest"]))
            with self.assertRaises(Problem):
                resolve(db, actor, row["id"])

    def test_version_retention_upgrade_rollback(self):
        row = self.approve()
        expected = hashlib.sha256(
            json.dumps(
                {**MANIFEST, **RESOURCE_DEFAULTS}, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        self.assertEqual(row["digest"], expected)
        self.act(row, "install", "Peer")
        self.act(row, "install", "Author")
        second = self.approve(version="1.1.0", budget=7)
        self.assertNotEqual(row["digest"], second["digest"])
        self.assertEqual(self.call(who="Peer")[1]["id"], row["id"])
        self.assertTrue(self.call(who="Peer")[1]["installed"])
        self.act(second, "install", "Peer")
        self.assertFalse(self.call(who="Peer")[1]["installed"])
        self.assertTrue(self.call(who="Author")[1]["installed"])
        original = self.act(row, "install", "Peer")
        self.assertTrue(original["installed"])
        self.assertEqual(
            [e["action"] for e in original["events"]][-2:], ["uninstall", "install"]
        )
        self.assertEqual(
            original["evaluation"]["evidence"], row["evaluation"]["evidence"]
        )
        self.assertFalse(self.act(row, "uninstall", "Peer")["installed"])

    def test_lifecycle_and_isolation(self):
        row = self.publish()
        for change in [{}, {"title": "Renamed"}]:
            with self.assertRaises(Problem):
                self.publish(**change)
        for action, who in [
            ("install", "Author"),
            ("evaluate", "Worker"),
            ("approve", "Author"),
            ("approve", "Lead"),
            ("revoke", "Peer"),
            ("evaluate", "Other"),
            ("revoke", "Other"),
        ]:
            with self.subTest(action=action, who=who), self.assertRaises(Problem):
                self.act(row, action, who)
        with self.assertRaises(Problem):
            self.call("harnesses", dict(MANIFEST, version="2.0.0"), "Peer")
        with self.assertRaises(Problem):
            self.call("harnesses", dict(MANIFEST, slug="sample-profiler"), "Lead")
        self.assertTrue(all(item["builtin"] for item in self.call(who="Other")))
        first = self.act(row, "evaluate", "Author")["evaluation"]
        peer = self.act(row, "evaluate", "Peer")["evaluation"]
        for field in ("summary", "evidence", "results", "steps", "verdict"):
            self.assertEqual(first[field], peer[field])
        self.assertIn("Direction changed.", peer["summary"])
        self.assertEqual(self.act(row, "approve")["status"], "approved")

    def test_static_checks_only(self):
        self.call()
        with patch("harness_store.subprocess.run") as execute:
            for change in [
                {"model": "lab-v1"},
                {"literature_query": "example", "version": "2.0.0"},
            ]:
                approved = self.approve(**change)
                self.assertEqual(approved["evaluation"]["verdict"], "validated")
                self.assertGreater(len(approved["permissions"]), 2)
            execute.assert_not_called()

    def test_reject_unknown_options_and_inconclusive_sample(self):
        for patch_data in [
            {"entry_point": "python -c anything"},
            {"license": " "},
            {"license": "x" * 101},
            {"memory_mib": 63},
            {"memory_mib": 1048577},
            {"cpu_cores": 0},
            {"cpu_cores": 257},
            {"cpu_cores": True},
            {"script": "arbitrary"},
            {"permissions": []},
            {"version": "01.0.0"},
            {"slug": "../bad"},
            {"model": "any"},
            {"timeout": True},
            {"budget": 4},
            {"context": 3},
            {"literature_query": "public", "timeout": 10},
            {"objective": "  "},
            {"status": "approved"},
        ]:
            with self.subTest(data=patch_data), self.assertRaises(Problem):
                self.publish(**patch_data)
        row = self.publish(context="Missing observations")
        self.assertEqual(
            self.act(row, "evaluate")["evaluation"]["verdict"], "inconclusive"
        )
        with self.assertRaises(Problem):
            self.act(row, "approve")

    def test_only_sufficient_capacity_can_reserve_a_stage(self):
        row = self.approve(cpu_cores=2, memory_mib=512)
        self.act(row, "install")
        self.call(
            "objectives", {"harness_id": row["id"], "harness_digest": row["digest"]}
        )
        for cores, memory in [(1, 512), (2, 256), (2, 512)]:
            session = self.call(
                "workers/register",
                {
                    "name": f"node-{cores}-{memory}",
                    "harness": "cpu",
                    "model": "cpu",
                    "stages": ["plan"],
                    "cpu_cores": cores,
                    "memory_mib": memory,
                },
                "Worker",
            )
            job = self.call("workers/poll", session, "Worker")["job"]
            if cores == 2 and memory == 512:
                self.assertEqual(job["stage"], "plan")
            else:
                self.assertIsNone(job)
                self.assertEqual(self.call("objectives")[0]["used"], 0)

    def test_revocation_stops_queued_and_active_work(self):
        row = self.approve()
        launch = {"harness_id": row["id"], "harness_digest": row["digest"]}
        with self.assertRaises(Problem):
            self.call("objectives", launch)
        for who in ("Peer", "Lead"):
            self.act(row, "install", who)
        for change in [
            {"harness_digest": "wrong"},
            {"budget": 7},
            {"model": "remote"},
            {"objective": "Different"},
            {"literature_query": "new network privilege"},
        ]:
            with self.subTest(change=change), self.assertRaises(Problem):
                self.call("objectives", {**launch, **change})
        for _ in range(2):
            o = self.call("objectives", launch)
            self.assertEqual(o["harness"]["digest"], row["digest"])
        session = self.call(
            "workers/register",
            {"name": "test", "harness": "cpu", "model": "cpu", "stages": ["plan"]},
            "Worker",
        )
        job = self.call("workers/poll", session, "Worker")["job"]
        self.assertEqual(job["stage"], "plan")
        self.act(row, "revoke")
        self.assertFalse(
            self.call("workers/heartbeat", dict(session, lease=job["lease"]), "Worker")[
                "active"
            ]
        )
        self.assertIsNone(self.call("workers/poll", session, "Worker")["job"])
        self.assertEqual(
            [o["status"] for o in self.call("objectives")], ["stopped", "stopped"]
        )
        self.assertFalse(self.call(who="Peer")[0]["installed"])
        for action in ("approve", "install", "evaluate"):
            with self.assertRaises(Problem):
                self.act(row, action)
        with self.assertRaises(Problem):
            self.call("objectives", launch)

    def test_graph_keeps_original_release_after_upgrade_and_revocation(self):
        first = self.approve()
        self.act(first, "install")
        launched = self.call(
            "objectives", {"harness_id": first["id"], "harness_digest": first["digest"]}
        )
        old = self.call("knowledge")
        second = self.approve(version="2.0.0", objective="Compare sample means.")
        self.act(second, "install")
        self.act(first, "revoke")
        source = f"objective:{launched['id']}"
        target = f"harness:{first['id']}"
        for graph in [old, self.call("knowledge", who="Peer")]:
            self.assertEqual(
                [
                    edge["target"]
                    for edge in graph["edges"]
                    if edge["source"] == source and edge["kind"] == "uses_harness"
                ],
                [target],
            )
            self.assertEqual(
                [n["digest"] for n in graph["nodes"] if n["id"] == target],
                [first["digest"]],
            )
        self.assertFalse(self.call("knowledge", who="Other")["nodes"])

    def test_isolated_cpu_and_resource_metadata(self):
        row = self.publish(cpu_cores=4, memory_mib=8192, license="  Lab use  ")
        self.assertEqual(
            (row["cpu_cores"], row["memory_mib"], row["license"]), (4, 8192, "Lab use")
        )
        with patch("harness_store.subprocess.run", wraps=subprocess.run) as run:
            result = self.act(row, "evaluate")
            self.assertEqual(result["evaluation"]["verdict"], "supported")
            args = run.call_args
            self.assertEqual(args.args[0][1:4], ["-I", "-B", "-S"])
            self.assertFalse(Path(args.kwargs["cwd"]).exists())
            self.assertEqual(args.kwargs["env"], {})
            self.assertEqual(args.kwargs["timeout"], 5)
        with (
            patch(
                "harness_store.subprocess.run",
                side_effect=subprocess.TimeoutExpired("cpu", 5),
            ),
            self.assertRaises(Problem),
        ):
            self.act(row, "evaluate")

    def test_legacy_digest_preserved(self):
        builtin = self.call()[0]
        for k, v in RESOURCE_DEFAULTS.items():
            self.assertEqual(builtin[k], v)
        original = {k: builtin[k] for k in MANIFEST}
        body = json.dumps(original, sort_keys=True, separators=(",", ":"))
        self.assertEqual(hashlib.sha256(body.encode()).hexdigest(), builtin["digest"])
