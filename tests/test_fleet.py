import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fleet
import node
from lab_access import LOCAL, Problem, authorized, issue, revoke

REG = {
    "name": "Research",
    "model": "cpu",
    "harness": "cpu",
    "stages": ["plan", "execute"],
}
JOB = {
    "objective_id": 51,
    "lease": "private-lease",
    "timeout": 120,
    "stage": "plan",
    "objective": "Compare baseline and candidate means.",
    "context": "Baseline: 1,2,3\nCandidate: 3,4,5",
    "steps": [],
    "results": [],
    "index": 0,
    "max_steps": 4,
}


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_ttl_and_capabilities(self):
        session = fleet.register(self.db, LOCAL, REG, 10)
        rows = fleet.list_workers(self.db, LOCAL, 39)
        self.assertEqual(len(rows), 1)
        self.assertNotIn(session["secret"], json.dumps(rows))
        (digest,) = self.db.execute("SELECT digest FROM fleet_workers").fetchone()
        self.assertNotEqual(digest, session["secret"].encode())
        self.assertTrue(fleet.matches(rows[0], "plan", "cpu"))
        self.assertFalse(fleet.matches(rows[0], "verify", "cpu"))
        self.assertFalse(fleet.matches(rows[0], "plan", "other-model"))
        row = fleet.list_workers(self.db, LOCAL, 40)[0]
        self.assertEqual(row["status"], "offline")
        self.assertFalse(fleet.matches(row, "plan", "cpu"))
        renewed = fleet.identify(self.db, LOCAL, session, 41)
        self.assertEqual(renewed["status"], "online")
        self.assertEqual(fleet.list_workers(self.db, LOCAL, 41), [renewed])

    def test_literature_permission_and_migration(self):
        self.db.execute("""CREATE TABLE fleet_workers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
            actor_id INTEGER NOT NULL, digest BLOB NOT NULL, name TEXT NOT NULL,
            model TEXT NOT NULL, harness TEXT NOT NULL, stages TEXT NOT NULL,
            last_seen REAL NOT NULL)""")
        self.db.execute(
            "INSERT INTO fleet_workers VALUES(1,'local',0,?,'Node','cpu','cpu','[]',1)",
            (b"x",),
        )
        prior = fleet.list_workers(self.db, LOCAL, 10)[0]
        self.assertIs(prior["literature"], False)
        self.assertEqual((prior["cpu_cores"], prior["memory_mib"]), (1, 256))
        session = fleet.register(self.db, LOCAL, dict(REG, literature=True), 11)
        self.assertIs(fleet.identify(self.db, LOCAL, session, 12)["literature"], True)
        self.assertIs(fleet.list_workers(self.db, LOCAL, 13)[0]["literature"], True)
        with self.assertRaises(Problem):
            fleet.register(self.db, LOCAL, dict(REG, literature="true"), 14)

    def test_literature_node_matching(self):
        from objectives import dispatch

        def call(path, data):
            return dispatch(self.db, LOCAL, "/api/" + path, data, False)

        call(
            "objectives",
            {"objective": "Check primary sources", "literature_query": "solar cells"},
        )
        offline = call("workers/register", REG)
        self.assertIsNone(call("workers/poll", offline)["job"])
        self.assertEqual(call("budget", None)["used"], 0)
        online = call("workers/register", dict(REG, literature=True))
        result = call("workers/poll", online)["job"]
        self.assertEqual(result["literature_query"], "solar cells")
        self.assertEqual(call("budget", None)["used"], 1)
        call("objectives", {"objective": "Compare mean values"})
        self.assertEqual(
            call("workers/poll", offline)["job"]["objective"], "Compare mean values"
        )

    def test_resources_are_fixed_at_registration(self):
        for cores, memory in [(1, 64), (4, 4096), (256, 1048576)]:
            config = {**REG, "cpu_cores": cores, "memory_mib": memory}
            session = fleet.register(self.db, LOCAL, config, 10)
            row = fleet.identify(
                self.db, LOCAL, {**session, "cpu_cores": 9, "memory_mib": 500}, 11
            )
            self.assertEqual((row["cpu_cores"], row["memory_mib"]), (cores, memory))
            self.assertIn(row, fleet.list_workers(self.db, LOCAL, 11))
        for key, invalid in [
            ("cpu_cores", [0, 257, None, True, "2", 1.0]),
            ("memory_mib", [63, 1048577, None, False, "512", 512.0]),
        ]:
            for value in invalid:
                with self.subTest(key=key, value=value), self.assertRaises(Problem):
                    fleet.register(self.db, LOCAL, {**REG, key: value}, 12)

    def test_invalid_registration(self):
        for changes in (
            {"name": ""},
            {"model": "any"},
            {"harness": "claude"},
            {"model": "claude"},
            {"stages": []},
            {"stages": ["execute", "execute"]},
            {"stages": [["execute"]]},
            {"secret": "secret"},
            {"harness": "tool"},
        ):
            with self.subTest(changes=changes), self.assertRaises(Problem):
                fleet.register(self.db, LOCAL, {**REG, **changes}, 20)

    def test_session_bound_to_actor_and_project(self):
        session = fleet.register(self.db, LOCAL, REG, 10)
        for actor in (dict(LOCAL, id=1), dict(LOCAL, project="other")):
            with self.assertRaises(Problem):
                fleet.identify(self.db, actor, session, 20)
        for changes in (
            {"id": True},
            {"id": 2**90},
            {"secret": "z" * 43},
            {"secret": None},
        ):
            with self.assertRaises(Problem):
                fleet.identify(self.db, LOCAL, {**session, **changes}, 25)
        self.assertEqual(fleet.list_workers(self.db, LOCAL, 41)[0]["status"], "offline")

    def test_revocation_hides_presence(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "lab.db"
            key = "Bearer " + issue(db_path, "project", "Worker", "worker")
            lead = "Bearer " + issue(db_path, "project", "Lead", "lead")
            with authorized(db_path, key) as (db, actor):
                session = fleet.register(db, actor, REG, 10)
                identifier = actor["id"]
            with authorized(db_path, lead) as (db, actor):
                self.assertEqual(
                    fleet.list_workers(db, actor, 11)[0]["id"], session["id"]
                )
            revoke(db_path, identifier)
            with authorized(db_path, lead) as (db, actor):
                self.assertEqual(fleet.list_workers(db, actor, 12), [])


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(
            **REG,
            stop_file=None,
            url="http://localhost:8765",
            timeout=30,
            executable=None,
            limit=1,
            watch_seconds=0,
        )
        self.session = {"id": 1, "secret": "private-secret"}

    @patch("node.post")
    def test_cli_resource_declaration(self, post):
        post.side_effect = [self.session, {"job": None}]
        with patch.object(
            sys, "argv", ["node.py", "--cpu-cores", "8", "--memory-mib", "8192"]
        ):
            node.main()
        data = post.call_args_list[0].args[2]
        self.assertEqual((data["cpu_cores"], data["memory_mib"]), (8, 8192))

    @patch("node.post")
    def test_independent_dispatch_and_limit(self, post):
        post.side_effect = [
            self.session,
            {"job": JOB},
            {"active": True},
            {"active": True},
            {},
        ]
        self.assertEqual(node.serve(self.args), 1)
        self.assertEqual(
            [c.args[1] for c in post.call_args_list],
            ["register", "poll", "heartbeat", "heartbeat", "submit"],
        )
        submitted = post.call_args.args[2]
        self.assertEqual(submitted["lease"], JOB["lease"])
        self.assertTrue(submitted["output"]["steps"])

    @patch("node.post")
    @patch("reasoning.perform")
    def test_cancellation_blocks_submission(self, perform, post):
        post.side_effect = [{"active": True}, {"active": False}, {}]
        with self.assertRaises(RuntimeError):
            node.execute(self.args, self.session, JOB)
        brief, _, _, timeout = perform.call_args.args
        self.assertEqual(timeout, 30)
        self.assertNotIn("lease", brief)
        self.assertNotIn("secret", brief)
        self.assertEqual(post.call_args.args[1], "fail")

    @patch("node.post")
    @patch("reasoning.perform")
    def test_literature_requires_opt_in(self, perform, post):
        job = dict(JOB, literature_query="test query")
        with self.assertRaises(RuntimeError):
            node.execute(self.args, self.session, job)
        perform.assert_not_called()
        self.args.allow_literature = True
        post.side_effect = [{"active": True}, {"active": True}, {}]
        node.execute(self.args, self.session, job)
        self.assertEqual(perform.call_args.args[0]["literature_query"], "test query")

    @patch("node.post")
    def test_stop_before_registration(self, post):
        self.args.stop_file = Path(__file__)
        with self.assertRaises(RuntimeError):
            node.serve(self.args)
        post.assert_not_called()

    def test_remote_cleartext_rejected(self):
        with (
            patch.dict(os.environ, {"RESEARCH_OS_TOKEN": "secret"}),
            self.assertRaises(ValueError),
        ):
            node.post("http://board.example", "poll", self.session)

    def test_external_opt_in(self):
        result = subprocess.run(
            [sys.executable, node.__file__, "--harness", "codex", "--model", "m"],
            capture_output=True,
            check=False,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--allow-external", result.stderr)


class NetworkIntegrationTests(unittest.TestCase):
    def test_two_nodes_across_http(self):
        import threading
        from contextlib import ExitStack

        from server import make_server, tasks

        with ExitStack() as stack:
            path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "test.db"
            server = stack.enter_context(make_server(0, path, shared=True))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            url = f"http://127.0.0.1:{server.server_port}"
            lead = "Bearer " + issue(path, "lab", "Lead", "lead")
            task = {key: JOB[key] for key in ("objective", "context")}
            tasks(path, "/api/objectives", task, authorization=lead, shared=True)

            def run(token, name, stages):
                result = subprocess.run(
                    [
                        sys.executable,
                        node.__file__,
                        "--url",
                        url,
                        "--name",
                        name,
                        "--stages",
                        stages,
                    ],
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=15,
                    env={**os.environ, "RESEARCH_OS_TOKEN": token},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn(token, result.stdout)
                return tasks(path, "/api/objectives", authorization=lead, shared=True)[
                    0
                ]

            token = issue(path, "lab", "Analyst", "worker")
            report = run(token, "Analyst", "plan,execute")
            self.assertEqual(report["status"], "verifying")
            # A new registration using the same actor is not an independent reviewer.
            self.assertEqual(run(token, "Reviewer", "verify")["status"], "verifying")
            report = run(issue(path, "lab", "Verifier", "worker"), "Verifier", "verify")
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["verification"]["verdict"], "supported")
