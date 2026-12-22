"""Project and evidence boundaries for persistent research knowledge."""

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import knowledge
from lab_access import Problem, authorized, issue
from reasoning import perform
from server import tasks


class GraphTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.tokens = {
            name: "Bearer " + issue(self.path, project, name, role)
            for project, name, role in (
                ("a", "Lead", "lead"),
                ("a", "Cam", "researcher"),
                ("a", "Sam", "researcher"),
                ("a", "Lab", "worker"),
                ("b", "Other", "lead"),
            )
        }

    def request(self, route="knowledge", data=None, who="Lead"):
        return tasks(
            self.path,
            "/api/" + route,
            data,
            authorization=self.tokens[who],
            shared=True,
        )

    def claim(self, title, body="Human observation", who="Cam"):
        return self.request("knowledge/claims", {"title": title, "body": body}, who)

    def nodes(self):
        return {n["id"]: n for n in self.request()["nodes"]}

    def test_restart_backfill_and_late_table_creation(self):
        self.request("demo", {})
        first = self.request()
        self.assertEqual(len(first["nodes"]), 2)
        with patch(
            "knowledge._task", side_effect=AssertionError("unchanged row reindexed")
        ):
            self.assertEqual(first, self.request())
        # The objectives table didn't exist on the initial read.
        self.request(
            "objectives", {"objective": "Compare test results", "context": "Test: 4, 9"}
        )
        self.assertIn("objective:1", self.nodes())
        self.assertEqual(self.request(who="Other"), {"nodes": [], "edges": []})
        with sqlite3.connect(self.path) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM knowledge_dirty").fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM knowledge_nodes").fetchone()[0], 3
            )
        with (
            authorized(self.path, self.tokens["Cam"]) as (db, actor),
            self.assertRaises(Problem),
        ):
            knowledge.snapshots(db, actor, ["task:1", "task:1"])

    def test_revisions_attachments_and_canonical_dois(self):
        self.request()
        self.request("demo", {})
        self.request("tasks/1/files", {"name": "observations.txt", "content": "YWJj"})
        prior = self.nodes()
        self.assertEqual(prior["task:1:submission:1"]["status"], "review")
        self.request("tasks/1/reopen", {"message": "Check references"})
        self.assertEqual(self.nodes()["task:1:submission:1"]["status"], "superseded")
        run = self.request(
            "tasks/1/claim", {"model": "demo", "worker": "Example"}, "Lab"
        )
        self.request(
            "tasks/1/submit",
            {
                "lease": run["lease"],
                "findings": "See 10.1234/ABC.",
                "artifacts": ["https://doi.org/10.1234/abc"],
            },
            "Lab",
        )
        self.request("tasks/1/accept", {"message": "Accepted as evidence"})
        graph = self.request()
        self.assertNotIn(run["lease"], json.dumps(graph))
        self.assertNotIn("YWJj", json.dumps(graph))
        nodes = self.nodes()
        self.assertEqual(nodes["file:1"]["size"], 3)
        self.assertEqual(
            nodes["task:1:submission:1"]["body"], prior["task:1:submission:1"]["body"]
        )
        self.assertEqual(nodes["task:1:submission:2"]["status"], "accepted")
        self.assertEqual(
            [k for k in nodes if k.startswith("paper:")], ["paper:10.1234/abc"]
        )
        self.assertEqual(
            {e["kind"] for e in graph["edges"]},
            {"received", "has_attachment", "supersedes", "cites", "references"},
        )
        self.assertEqual(self.request(who="Other"), {"nodes": [], "edges": []})

    def test_evidence_links_and_retraction_log(self):
        a = self.claim("Questionable difference")
        b = self.claim("Competing evidence")
        self.assertEqual(a["status"], "asserted")
        payload = {
            "source": a["id"],
            "target": b["id"],
            "kind": "contradicts",
            "note": "Different measurement windows.",
        }
        link = self.request("knowledge/links", payload, "Cam")
        self.assertEqual(link["author"], "Cam")
        self.assertTrue(link["can_retract"])
        self.assertFalse(self.request(who="Sam")["edges"][0]["can_retract"])
        endpoint = f"knowledge/links/{link['id']}/retract"
        for route, body, who in [
            ("knowledge/links", payload, "Cam"),
            ("knowledge/links", dict(payload, note=" "), "Lead"),
            ("knowledge/links", dict(payload, kind="bad"), "Cam"),
            ("knowledge/links", dict(payload, target=a["id"]), "Cam"),
            ("knowledge/links", payload, "Lab"),
            ("knowledge/claims", {"title": "new", "body": "text"}, "Lab"),
            (endpoint, {"note": "not mine"}, "Sam"),
            (endpoint, {"note": "invalid"}, "Other"),
        ]:
            with self.assertRaises(Problem):
                self.request(route, body, who)
        self.request(endpoint, {"note": "Adjusted for cohort."}, "Lead")
        self.assertEqual(self.request()["edges"], [])
        records = self.request("knowledge/retractions")["retractions"]
        self.assertEqual(records[0]["link"]["id"], link["id"])
        self.assertEqual(records[0]["retraction"]["author"], "Lead")
        self.assertEqual(
            self.request("knowledge/retractions", who="Other")["retractions"], []
        )
        with sqlite3.connect(self.path) as db:
            raw, audit = db.execute(
                "SELECT payload,retraction FROM knowledge_edges"
            ).fetchone()
            self.assertEqual(json.loads(raw)["note"], payload["note"])
            self.assertEqual(json.loads(audit)["author"], "Lead")
        self.assertNotEqual(
            self.request("knowledge/links", payload, "Cam")["id"], link["id"]
        )

    def test_concurrent_annotation(self):
        a, b = self.claim("A"), self.claim("B")
        data = {
            "source": a["id"],
            "target": b["id"],
            "kind": "supports",
            "note": "Same data source",
        }

        def add(_):
            try:
                self.request("knowledge/links", data)
                return 200
            except Problem as e:
                return e.status

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sorted(pool.map(add, range(4))), [200, 409, 409, 409])
        self.assertEqual(len(self.request()["edges"]), 1)

    def test_snapshot_reuse_and_cross_project_denial(self):
        ref = self.claim("Dataset A", "A reproducible finding.")
        external = self.claim("Dataset B", who="Other")
        goal = {
            "objective": "Retry the analysis",
            "model": "research-agent",
            "knowledge_ids": [ref["id"]],
        }
        objective = self.request("objectives", goal)
        self.assertIn(ref["body"], objective["context"])
        self.assertEqual(objective["knowledge_sources"][0]["status"], "asserted")
        edge = self.request()["edges"][0]
        self.assertEqual(
            (edge["kind"], edge["source"], edge["target"]),
            ("uses_context", "objective:1", ref["id"]),
        )
        self.assertFalse(edge["can_retract"])
        self.assertEqual(
            self.request("knowledge/search", {"query": "dataset A"}, "Other"),
            {"nodes": []},
        )
        self.assertEqual(
            len(
                self.request("knowledge/search", {"query": "REPRODUCIBLE", "limit": 1})[
                    "nodes"
                ]
            ),
            1,
        )
        with self.assertRaises(Problem):
            self.request("objectives", dict(goal, knowledge_ids=[external["id"]]))
        with self.assertRaises(Problem):
            self.request(
                "knowledge/links",
                {
                    "source": ref["id"],
                    "target": external["id"],
                    "kind": "supports",
                    "note": "invalid",
                },
            )

    def test_dispute_does_not_validate_step(self):
        self.request(
            "objectives", {"objective": "Estimate mean", "context": "Sample: 1,2,3"}
        )
        for who, stages in (("Lab", ["plan", "execute"]), ("Sam", ["verify"])):
            session = self.request(
                "workers/register",
                {"name": who, "harness": "cpu", "model": "cpu", "stages": stages},
                who,
            )
            for stage in stages:
                job = self.request("workers/poll", session, who)["job"]
                output = perform(job, "cpu", "cpu", 10)
                if stage == "execute":
                    output["summary"] = "Unsupported conclusion"
                self.request(
                    "workers/submit",
                    dict(session, lease=job["lease"], output=output),
                    who,
                )
                self.request()
        nodes = self.nodes()
        self.assertEqual(nodes["objective:1:verification"]["status"], "disputed")
        self.assertEqual(nodes["objective:1:verification"]["author"], "Sam")
        self.assertEqual(nodes["objective:1:finding:1"]["status"], "unverified")
        self.assertEqual(
            {e["kind"] for e in self.request()["edges"]},
            {"has_step", "produced", "reviews", "assesses"},
        )

    def test_harness_provenance_survives_revocation(self):
        item = self.request("harnesses")[0]
        hid = item["id"]
        self.request(f"harnesses/{hid}/install", {})
        study = self.request(
            "objectives", {"harness_id": hid, "harness_digest": item["digest"]}
        )
        self.assertEqual(study["harness"]["version"], item["version"])
        self.assertEqual(self.nodes()[f"harness:{hid}"]["digest"], item["digest"])
        self.request(f"harnesses/{hid}/revoke", {})
        with self.assertRaises(Problem):
            self.request(
                "objectives", {"harness_id": hid, "harness_digest": item["digest"]}
            )
        self.assertEqual(self.nodes()[f"harness:{hid}"]["digest"], item["digest"])
        self.assertIn("uses_harness", {e["kind"] for e in self.request()["edges"]})
