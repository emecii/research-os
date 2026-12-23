"""Exercise private session routes against a real shared SQLite board."""

import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import time

from lab_access import Problem, initialize, issue
from server import tasks

CONFIG = {
    "title": "General proof",
    "harness": "codex",
    "model": "demo",
    "mode": "interactive",
}


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "board.db"
        self.auth = {
            name: issue(self.path, project, name, role)
            for name, project, role in [
                ("PI", "lab", "lead"),
                ("Author", "lab", "researcher"),
                ("Agent", "lab", "worker"),
                ("Other", "other", "lead"),
            ]
        }
        self.session = self.call(data=CONFIG)
        self.sid = self.session["id"]
        self.auth["Runner"] = self.action("key")["token"]

    def call(self, tail="", data=None, who="PI"):
        return tasks(
            self.path, "/api/sessions" + tail, data, "Bearer " + self.auth[who], True
        )

    def action(self, action, who="PI", sid=None, **data):
        return self.call(f"/{sid or self.sid}/{action}", data, who)

    def poll(self):
        return self.action("poll", "Runner")["job"]

    def current(self):
        return next(s for s in self.call()["sessions"] if s["id"] == self.sid)

    def test_import_is_private_idle_and_available_to_next_provider(self):
        imported = {"provider": "claude", "messages": [
            {"role": "user", "text": "Check the special case"},
            {"role": "assistant", "text": "N=4 holds"},
        ]}
        row = self.call(data=dict(CONFIG, imported=imported))
        self.assertEqual(row["status"], "idle")
        self.assertEqual(row["messages"][1]["imported_from"], "claude")
        self.assertFalse(self.call(who="Author")["sessions"])
        sid = row["id"]
        self.auth["New"] = self.action("key", sid=sid)["token"]
        self.assertIsNone(self.action("poll", "New", sid=sid)["job"])
        self.action("send", sid=sid, text="Prove it for N")
        job = self.action("poll", "New", sid=sid)["job"]
        self.assertEqual(job["harness"], "codex")
        self.assertIn("N=4 holds", job["prompt"])
        self.assertIn("Prove it for N", job["prompt"])
        self.assertIn("imported_from", job["prompt"])
        self.action("finish", "New", sid=sid, lease=job["lease"], text="Follow-up", done=True)
        saved = next(s for s in self.call()["sessions"] if s["id"] == sid)
        self.assertEqual(len(saved["messages"]), 4)
        self.assertNotIn("imported_from", saved["messages"][-1])

    def test_reject_unsafe_imports_before_saving(self):
        msg = {"role": "assistant", "text": "hello"}
        for messages in [[], [dict(msg, role="system")], [dict(msg, tool_call={})],
                         [dict(msg, role="tool")], [dict(msg, id=3)], [msg] * 81,
                         [dict(msg, text="a" * 64000)] * 2, [None]]:
            with self.assertRaises(Problem):
                self.call(data=dict(CONFIG, imported={"provider": "codex", "messages": messages}))
        self.assertEqual(len(self.call()["sessions"]), 1)

    def test_owner_bound_access_and_scope(self):
        for who in ("Author", "Other"):
            self.assertEqual([], self.call(who=who)["sessions"])
            for action in ("key", "send", "file", "disconnect"):
                with self.assertRaises(Problem):
                    self.action(action, who)
        self.assertEqual("Author", self.call(data=CONFIG, who="Author")["author"])
        for who in ("Agent", "Runner"):
            with self.assertRaises(Problem):
                self.call(who=who)
            with self.assertRaises(Problem):
                self.action("send", who, text="inject")
        alternate = self.call(data=CONFIG)
        with self.assertRaises(Problem):
            self.action("poll", "Runner", sid=alternate["id"])
        for who in ("PI", "Author", "Agent"):
            with self.assertRaises(Problem):
                self.action("poll", who)
        self.assertIsNone(self.poll())
        self.assertTrue(self.current()["connected"])
        self.action("disconnect")
        self.assertFalse(self.current()["connected"])
        with self.assertRaises(Problem):
            self.poll()

    def test_replay_protection_stream_files_and_persistence(self):
        self.action("file", name="proof.tex", content="N=4\n")
        self.action("send", text="Explain case four.")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs = list(pool.map(lambda _: self.poll(), range(2)))
        self.assertEqual(sum(bool(j) for j in jobs), 1)
        job = next(j for j in jobs if j)
        self.assertIn("N=4", job["prompt"])
        self.assertNotIn(job["lease"], job["prompt"])
        self.assertNotIn(self.auth["Runner"], job["prompt"])
        for action, data in [
            ("send", dict(text="next")),
            ("file", dict(name="proof.tex", content="edit")),
            ("remove-file", dict(name="proof.tex")),
        ]:
            with self.assertRaises(Problem):
                self.action(action, **data)
        self.assertFalse(
            self.action("pulse", "Runner", lease="invalid", partial="x")["active"]
        )
        self.assertTrue(
            self.action("pulse", "Runner", lease=job["lease"], partial="working")[
                "active"
            ]
        )
        self.assertEqual("working", self.current()["partial"])
        result = dict(
            lease=job["lease"],
            text="Findings for four.",
            done=False,
            files=[dict(name="lemma.md", content="Assumption A")],
        )
        self.action("finish", "Runner", **result)
        with self.assertRaises(Problem):
            self.action("finish", "Runner", **result)
        initialize(self.path, True)
        row = self.current()
        self.assertEqual(row["status"], "idle")
        self.assertEqual(row["partial"], "")
        self.assertEqual([m["id"] for m in row["messages"]], [1, 2])
        self.assertEqual([m["role"] for m in row["messages"]], ["user", "assistant"])
        self.assertEqual(len(row["files"]), 2)
        self.action("remove-file", name="proof.tex")
        self.action("send", text="Can it be generalized?")
        prompt = self.poll()["prompt"]
        self.assertIn("Findings for four.", prompt)
        self.assertIn("Assumption A", prompt)
        self.assertNotIn("proof.tex", prompt)

    def test_lease_expiry_stop_retry_and_disconnection(self):
        self.action("send", text="Check a lemma")
        lease = self.poll()["lease"]
        with patch("sessions.time.time", return_value=time.time() + 31):
            self.assertEqual("failed", self.current()["status"])
        self.action("retry")
        next_lease = self.poll()["lease"]
        self.assertNotEqual(lease, next_lease)
        self.action("stop")
        self.assertFalse(self.action("pulse", "Runner", lease=next_lease)["active"])
        self.assertIsNone(self.poll())
        with self.assertRaises(Problem):
            self.action("finish", "Runner", lease=next_lease, text="old", done=True)
        self.action("retry")
        self.poll()
        self.auth["Runner"] = self.action("key")["token"]
        self.assertIsNone(self.poll())
        self.assertEqual("failed", self.current()["status"])
        self.action("retry")
        self.action(
            "fail", "Runner", lease=self.poll()["lease"], message="Provider unavailable"
        )
        self.assertEqual("Provider unavailable", self.current()["error"])
        self.assertEqual(len(self.current()["messages"]), 1)

    def test_autonomous_turn_limit_early_stop_and_budget(self):
        for stop in (True, False):
            self.sid = self.call(
                data={**CONFIG, "mode": "autonomous", "turns": 2, "prompt": "Start."}
            )["id"]
            self.auth["Runner"] = self.action("key")["token"]
            job = self.poll()
            self.action("finish", "Runner", lease=job["lease"], text="One", done=stop)
            if not stop:
                second = self.poll()
                self.assertIn("One", second["prompt"])
                self.action(
                    "finish", "Runner", lease=second["lease"], text="Two", done=False
                )
            self.assertIsNone(self.poll())
            self.assertEqual(0, self.current()["turns_left"])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(
                3,
                db.execute(
                    "SELECT used FROM allocation WHERE project='lab'"
                ).fetchone()[0],
            )
            db.execute("UPDATE allocation SET daily_limit=3")
        self.action("send", text="One more")
        self.assertIsNone(self.poll())
        self.assertEqual("failed", self.current()["status"])

    def test_sessions_compete_for_project_capacity(self):
        tasks(
            self.path,
            "/api/budget",
            {"daily_limit": 4, "concurrency": 1},
            "Bearer " + self.auth["PI"],
            True,
        )
        self.action("send", text="First task")
        job = self.poll()
        second = self.call(data={**CONFIG, "prompt": "Second task"})
        self.auth["OtherRunner"] = self.action("key", sid=second["id"])["token"]
        self.assertIsNone(self.action("poll", "OtherRunner", sid=second["id"])["job"])
        self.action("finish", "Runner", lease=job["lease"], text="Complete", done=True)
        self.assertIsNotNone(
            self.action("poll", "OtherRunner", sid=second["id"])["job"]
        )
        budget = tasks(
            self.path, "/api/budget", None, "Bearer " + self.auth["PI"], True
        )
        self.assertEqual((budget["used"], budget["running"]), (2, 1))

    def test_invalid_inputs_do_not_replace_files(self):
        for change in (
            {"turns": True},
            {"turns": 5},
            {"harness": "cpu"},
            {"model": "-v"},
            {"title": " "},
            {"parent": {"handoff_id": 1}},
        ):
            with self.assertRaises(Problem):
                self.call(data={**CONFIG, **change})
        self.action("file", name="report.md", content="version 1")
        self.action("file", name="report.md", content="version 2")
        for name in (
            "../../test",
            "dir/file",
            "C:\\a",
            "..",
            "\n",
            "file\0.txt",
            "REPORT.md",
        ):
            with self.assertRaises(Problem):
                self.action("file", name=name, content="No")
        self.action("send", text="review")
        job = self.poll()
        with self.assertRaises(Problem):
            self.action(
                "finish",
                "Runner",
                lease=job["lease"],
                text="Hi",
                done=True,
                files=[{"name": "../a", "content": "text"}],
            )
        self.assertEqual(
            [{"name": "report.md", "content": "version 2"}], self.current()["files"]
        )

    def test_local_workspace(self):
        db = self.path.with_name("local.db")
        initialize(db, False)
        sid = tasks(db, "/api/sessions", {**CONFIG, "prompt": "Research"})["id"]
        job = tasks(db, f"/api/sessions/{sid}/poll", {})["job"]
        self.assertTrue(tasks(db, "/api/sessions")["sessions"][0]["connected"])
        self.assertTrue(
            tasks(
                db,
                f"/api/sessions/{sid}/finish",
                dict(lease=job["lease"], text="Answer", done=True),
            )["ok"]
        )
