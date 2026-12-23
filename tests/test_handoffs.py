"""A role boundary on each hop, immutable evidence, and independent branches."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import handoffs
import sessions
from lab_access import Problem, authorized, issue, revoke
from server import tasks

CLAUDE = {"harness": "claude", "model": "sonnet"}


class Handoffs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "lab.db"
        self.auth = {
            name: "Bearer " + issue(self.db, project, name, role)
            for project, name, role in [
                ("lab", "Lead", "lead"),
                ("lab", "Kim", "researcher"),
                ("lab", "Lee", "researcher"),
                ("lab", "Bot", "worker"),
                ("other", "Away", "lead"),
            ]
        }
        self.members = {m["name"]: m["id"] for m in self.call("sessions")["members"]}
        self.parent = self.call(
            "sessions", {"title": "Base case", "harness": "codex", "model": "gpt-test"}
        )["id"]
        with authorized(self.db, self.auth["Lead"]) as (db, actor):
            row = sessions.owned(db, actor, self.parent)
            sessions.append_message(row, "user", "Private user question")
            sessions.append_message(row, "assistant", "Established for n = 4")
            row["files"] = [
                {"name": "proof.tex", "content": "Base case proof"},
                {"name": "notes.md", "content": "Private user notes"},
            ]
            sessions.save(db, row)
        self.select = {
            "session_id": self.parent,
            "title": "Generalize to n",
            "criteria": "Prove or disprove",
            "message_ids": [2],
            "files": ["proof.tex"],
        }
        self.draft = self.call("handoffs/draft", self.select)
        self.save = dict(
            self.select,
            source_digest=self.draft["digest"],
            markdown="A new research brief",
        )
        self.cp = self.call("handoffs/checkpoints", self.save)

    def call(self, route, data=None, as_user="Lead"):
        return tasks(
            self.db,
            "/api/" + route,
            data,
            authorization=self.auth[as_user],
            shared=True,
        )

    def denied(self, status, route, data, as_user="Lead"):
        with self.assertRaises(Problem) as failure:
            self.call(route, data, as_user)
        self.assertEqual(failure.exception.status, status)

    def publish(self, to=None):
        handoff = self.call(
            "handoffs",
            {
                "checkpoint_id": self.cp["id"],
                "assignee_id": self.members[to] if to else None,
            },
        )
        return "handoffs/" + str(handoff["id"])

    def test_conversation_delegation_is_atomic_private_and_retryable(self):
        route = "handoffs/delegate"
        one = dict(message_id=2, title="Proof", brief="Extend the result",
                   criteria="Check the base case", assignee_id=self.members["Kim"])
        two = dict(one, message_id=1, title="Counterexample",
                   brief="Try a counterexample", assignee_id=self.members["Lee"])
        data = dict(session_id=self.parent, request_key="batch", tasks=[one, two])
        self.denied(403, route, data, "Bot")
        self.denied(404, route, data, "Kim")
        for invalid in (dict(two, assignee_id=None), dict(two, assignee_id=self.members["Lead"]),
                        dict(two, files=["notes.md"]), dict(two, criteria="")):
            self.denied(400, route, dict(data, tasks=[one, invalid]))
        self.denied(404, route, dict(data, tasks=[one, dict(two, assignee_id=9999)]))
        self.denied(409, route, dict(data, tasks=[one, dict(two, message_id=9999)]))
        self.assertEqual(len(self.call("sessions")["checkpoints"]), 1)
        self.assertEqual(self.call("handoffs")["handoffs"], [])
        ids = self.call(route, data)
        self.assertEqual(self.call(route, data), ids)
        self.denied(409, route, dict(data, tasks=[one]))
        self.assertEqual(len(self.call("handoffs")["handoffs"]), 2)
        for name, own, other in (("Kim", one, two), ("Lee", two, one)):
            share, = self.call("handoffs", None, name)["handoffs"]
            cp = share["checkpoint"]
            self.assertEqual(cp["messages"], [])
            self.assertEqual(cp["files"], [])
            branch = self.call(f"handoffs/{share['id']}/continue", CLAUDE, name)
            self.assertEqual([f["name"] for f in branch["files"]], ["research.md"])
            content = branch["files"][0]["content"]
            self.assertIn(own["brief"], content)
            self.assertNotIn(other["brief"], content)
            self.assertNotIn("Private", content)
            self.assertNotIn("Established for", content)

    def test_consent_and_single_synthesis_from_accepted_evidence(self):
        data = dict(self.plan([], []), synthesize=True)
        self.denied(400, "handoffs/delegate", dict(data, synthesize="true"))
        ids = self.call("handoffs/delegate", data)
        self.assertEqual(self.call("handoffs/delegate", data), ids)
        path = f"sessions/{self.parent}/"
        for i, hid in enumerate(ids):
            route = f"handoffs/{hid}/"
            branch = self.call(route + "continue", CLAUDE, "Kim")
            view = self.call(route + "submit", dict(
                session_id=branch["id"], summary=f"Accepted finding {i}"), "Kim")
            review = dict(contribution_id=view["contributions"][0]["id"],
                          decision="accept", note="Private review")
            self.call(route + "review", review)
            self.denied(409, route + "review", review)
            row = self.call("sessions")["sessions"][0]
            self.assertEqual(row["status"], "queued" if i else "idle")
        self.assertEqual(len(row["syntheses"]), 1)
        self.denied(409, path + "cancel-synthesis", dict(id=ids[0]))
        self.auth["Runner"] = "Bearer " + self.call(path + "key", {})["token"]
        job = self.call(path + "poll", {}, "Runner")["job"]
        for value in ("Private user", "Private review", "Base case proof", "Established for"):
            self.assertNotIn(value, job["prompt"])
        for i in range(2):
            self.assertIn(f"Accepted finding {i}", job["prompt"])
        self.call(path + "finish", dict(lease=job["lease"], text="Updated file: report.md", done=False,
                  files=[dict(name="report.md", content="Final report"), dict(name="unsafe.txt", content="ignored")]), "Runner")
        row = self.call("sessions")["sessions"][0]
        self.assertEqual(row["status"], "idle")
        self.assertEqual(row["messages"][-1]["id"], row["syntheses"][0]["reply_id"])
        self.assertEqual(row["messages"][-1]["report_for"], ids[0])
        self.assertNotIn("unsafe.txt", str(row["files"]))
        self.assertNotIn("report.md", str(row["files"]))
        self.assertEqual(row["messages"][-1]["text"], "Final report")

    def test_cancel_synthesis_keeps_handoff(self):
        hid, = self.call("handoffs/delegate", dict(self.plan([]), synthesize=True))
        path = f"sessions/{self.parent}/cancel-synthesis"
        self.denied(404, path, dict(id=hid), "Lee")
        self.call(path, dict(id=hid))
        branch = self.call(f"handoffs/{hid}/continue", CLAUDE, "Kim")
        view = self.call(f"handoffs/{hid}/submit", dict(
            session_id=branch["id"], summary="Evidence"), "Kim")
        self.call(f"handoffs/{hid}/review", dict(
            contribution_id=view["contributions"][0]["id"], decision="accept", note="Read"))
        self.assertEqual(self.call("sessions")["sessions"][0]["status"], "idle")

    def plan(self, *dependencies):
        return dict(
            session_id=self.parent,
            request_key="plan",
            tasks=[
                dict(
                    message_id=2, title=f"Restricted task {i}", brief=f"Private brief {i}",
                    criteria=f"Private criteria {i}", assignee_id=self.members["Kim"],
                    depends_on=deps,
                )
                for i, deps in enumerate(dependencies, 1)
            ],
        )

    def test_plan_rejects_bad_edges_without_saving_and_supports_forward_references(self):
        for bad in (None, "2", 2, {}, [False], [2.0], [[2]], [2, 2], [0], [-1], [4], [1]):
            self.denied(400, "handoffs/delegate", self.plan(bad, [], []))
        self.denied(400, "handoffs/delegate", self.plan([2], [3], [1]))
        self.denied(400, "handoffs/delegate", self.plan([], [3], [2]))
        self.assertEqual(self.call("handoffs")["handoffs"], [])
        self.assertEqual(len(self.call("handoffs")["checkpoints"]), 1)
        data = self.plan([2, 3], [], [2])
        ids = self.call("handoffs/delegate", data)
        self.assertEqual(ids, self.call("handoffs/delegate", data))
        self.denied(409, "handoffs/delegate", self.plan([2], [], [2]))
        views = {h["id"]: h for h in self.call("handoffs")["handoffs"]}
        self.assertEqual(len(views), 3)
        self.assertEqual([views[i]["ready"] for i in ids], [False, True, False])
        self.assertEqual(views[ids[1]]["downstream_count"], 2)
        self.assertEqual([d["id"] for d in views[ids[0]]["dependencies"]], ids[1:])
        self.assertEqual(views[ids[0]]["dependencies"][0]["title"], "Restricted task 2")
        # Re-publishing a checkpoint cannot bypass /continue on a blocked handoff.
        self.denied(409, "handoffs", {"checkpoint_id": views[ids[0]]["checkpoint"]["id"]})

    def test_parallel_plan_requires_all_acceptances_and_only_releases_reviewed_excerpts(self):
        data = self.plan([], [], [1, 2])
        data["tasks"][2]["assignee_id"] = self.members["Lee"]
        # Global IDs deliberately differ from task positions.
        self.publish("Kim")
        a, b, final = self.call("handoffs/delegate", data)
        self.assertNotEqual(a, 1)
        final_route = f"handoffs/{final}/continue"

        def recipient():
            handoff, = self.call("handoffs", as_user="Lee")["handoffs"]
            return handoff

        def source_status():
            with authorized(self.db, self.auth["Lead"]) as (db, actor):
                row = sessions.owned(db, actor, self.parent)
                tasks = handoffs.session_progress(db, row)["tasks"]
                return next(t for t in tasks if t["id"] == final)

        self.assertFalse(recipient()["ready"])
        self.assertEqual(source_status()["waiting_for"], [a, b])
        self.assertEqual(self.call("handoffs", as_user="Away")["handoffs"], [])
        for who in ("Lead", "Lee"):
            self.denied(409, final_route, dict(CLAUDE, prompt="Do not start"), who)
        self.denied(404, final_route, CLAUDE, "Kim")
        self.denied(404, f"handoffs/{a}/continue", CLAUDE, "Lee")
        self.assertEqual(self.call("sessions", as_user="Lee")["sessions"], [])
        branches = {
            i: self.call(f"handoffs/{i}/continue", CLAUDE, "Kim")["id"] for i in (a, b)
        }
        submission = dict(session_id=branches[a], summary="Private proposal A", files=["research.md"])
        self.call(f"handoffs/{a}/progress", {"note": "Private progress"}, "Kim")
        self.denied(400, f"handoffs/{a}/submit", dict(submission, shared_summary="Bypass"), "Kim")
        view = self.call(f"handoffs/{a}/submit", submission, "Kim")
        self.assertEqual(view["downstream_audiences"], [])
        self.assertEqual(view["downstream_count"], 0)
        first = view["contributions"][0]["id"]
        review = dict(contribution_id=first, decision="accept", note="Private review")
        self.denied(403, f"handoffs/{a}/review", review, "Kim")
        self.denied(400, f"handoffs/{a}/review", dict(review, shared_summary="x" * 4001))
        self.denied(400, f"handoffs/{a}/review",
                    dict(review, decision="revise", shared_summary="Premature release"))
        self.assertFalse(recipient()["ready"])
        accepted = self.call(f"handoffs/{a}/review", dict(review, shared_summary="Safe A"))
        self.assertTrue(accepted["released"])
        self.assertEqual(accepted["downstream_audiences"], [f"Lee · #{self.members['Lee']}"])
        self.assertEqual(recipient()["dependencies"], [
            {"id": a, "accepted": True, "summary": "Safe A"},
            {"id": b, "accepted": False, "summary": ""},
        ])
        self.assertEqual(source_status()["waiting_for"], [b])
        self.denied(409, final_route, CLAUDE, "Lee")

        # A change request, then a resubmission, must not release the gate early.
        submit_b = dict(session_id=branches[b], summary="Private proposal B")
        for decision in ("revise", "accept"):
            result = self.call(f"handoffs/{b}/submit", submit_b, "Kim")
            self.denied(409, final_route, CLAUDE, "Lee")
            self.call(f"handoffs/{b}/review", dict(
                contribution_id=result["contributions"][-1]["id"],
                decision=decision, note="Private review",
            ))
        self.assertTrue(recipient()["ready"])
        self.assertEqual(source_status()["waiting_for"], [])
        self.assertEqual(source_status()["depends_on"], [a, b])
        self.assertTrue(source_status()["ready"])
        branch = self.call(final_route, dict(CLAUDE, prompt="Synthesize"), "Lee")
        self.assertEqual(self.call(final_route, CLAUDE, "Lee")["id"], branch["id"])
        files = {f["name"]: f["content"] for f in branch["files"]}
        self.assertEqual(set(files), {"research.md", "prerequisites.md"})
        self.assertIn("Safe A", files["prerequisites.md"])
        self.assertIn("Accepted without a shared summary", files["prerequisites.md"])
        key = self.call(f"sessions/{branch['id']}/key", {}, "Lee")["token"]
        job = tasks(self.db, f"/api/sessions/{branch['id']}/poll", {}, "Bearer " + key, True)["job"]
        self.assertIn("Safe A", job["prompt"])
        visible = json.dumps([recipient(), branch, job["prompt"]])
        for private in ("Private proposal", "Private progress", "Private review", "Private brief 1",
                        "Restricted task 2", "Private criteria 2", "Kim", "proof.tex", "notes.md"):
            self.assertNotIn(private, visible)

    def test_open_plan_pins_first_accepted_release_for_every_later_branch(self):
        data = self.plan([], [1])
        for item in data["tasks"]:
            item["assignee_id"] = "project"
        start, final = self.call("handoffs/delegate", data)
        route = f"handoffs/{start}"
        self.assertEqual(self.call("handoffs")["handoffs"][-1]["downstream_audiences"],
                         ["Anyone in the project"])
        for i, collaborator in enumerate(("Kim", "Lee")):
            branch = self.call(route + "/continue", CLAUDE, collaborator)
            view = self.call(route + "/submit", dict(
                session_id=branch["id"], summary=f"Private {collaborator} result"
            ), collaborator)
            cid = view["contributions"][0]["id"]
            decision = dict(contribution_id=cid, decision="accept")
            if i == 0:
                decision["shared_summary"] = "Original release"
            else:
                self.denied(400, route + "/review", dict(decision, shared_summary="Replacement"))
            self.call(route + "/review", decision)
            child = self.call(f"handoffs/{final}/continue", CLAUDE, collaborator)
            self.assertIn("Original release", child["files"][-1]["content"])
        self.assertEqual(len(self.call("handoffs")["handoffs"][-1]["contributions"]), 2)

    def test_owner_progress_snapshot_is_private_and_distinguishes_pickup(self):
        route = self.publish()
        def status():
            return self.call("handoffs")["handoffs"][0]["progress"]

        def ask():
            self.call(f"sessions/{self.parent}/send", {"text": "What is delegated?"})
            key = self.call(f"sessions/{self.parent}/key", {})["token"]
            job = tasks(self.db, f"/api/sessions/{self.parent}/poll", {},
                        "Bearer " + key, True)["job"]
            self.call(f"sessions/{self.parent}/stop", {})
            return job["prompt"]

        self.assertEqual(status(), [])
        self.denied(403, route + "/progress", {"note": "test"}, "Lee")
        self.call(route + "/continue", CLAUDE)
        self.assertTrue(status()[0]["own_copy"])
        self.assertIn('"picked_up": false', ask())
        sid = self.call(route + "/continue", dict(CLAUDE, prompt="Private draft"), "Kim")["id"]
        self.assertEqual(status()[1]["state"], "queued")
        key = self.call(f"sessions/{sid}/key", {}, "Kim")["token"]
        job = tasks(self.db, f"/api/sessions/{sid}/poll", {}, "Bearer " + key, True)["job"]
        tasks(self.db, f"/api/sessions/{sid}/pulse",
              dict(lease=job["lease"], partial="Private scratch"), "Bearer " + key, True)
        self.assertEqual(status()[1]["state"], "running")
        self.call(route + "/progress", {"note": "Two checks left"}, "Kim")
        self.assertEqual(status()[1]["note"], "Two checks left")
        self.assertNotIn("Private scratch", json.dumps(self.call("handoffs")))
        self.assertNotIn("Two checks left", json.dumps(self.call("handoffs", None, "Lee")))
        prompt = ask()
        self.assertIn('"running": 1', prompt)
        self.assertIn('"picked_up": true', prompt)
        for private in ["Two checks left", "Private draft", "Private scratch", "Kim"]:
            self.assertNotIn(private, prompt)
        self.call(f"sessions/{sid}/stop", {}, "Kim")
        self.assertEqual(status()[1]["state"], "stopped")
        self.call(route + "/submit", dict(session_id=sid, summary="Evidence"), "Kim")
        self.assertEqual(status()[1]["review"], "review")
        self.denied(409, route + "/progress", {"note": "test"}, "Kim")

    def test_named_share_no_unselected_content(self):
        self.assertEqual(set(self.members), {"Lead", "Kim", "Lee"})
        self.assertEqual(self.call("sessions", None, "Kim")["checkpoints"], [])
        self.assertEqual(self.call("sessions", None, "Kim")["handoffs"], [])
        self.assertIn("Established for n = 4", self.draft["markdown"])
        self.assertNotIn("Private", self.draft["markdown"])
        self.assertEqual(
            self.cp["files"][0]["sha256"],
            hashlib.sha256(b"Base case proof").hexdigest(),
        )
        self.call(
            f"sessions/{self.parent}/file", {"name": "proof.tex", "content": "Changed"}
        )
        self.denied(409, "handoffs/checkpoints", self.save)
        route = self.publish("Kim")
        self.assertEqual(self.publish("Kim"), route)
        for user in ["Lee", "Away"]:
            self.assertEqual(self.call("sessions", None, user)["handoffs"], [])
            self.denied(404, route + "/continue", CLAUDE, user)
        self.denied(403, route + "/continue", CLAUDE, "Bot")
        self.denied(404, "handoffs", {"checkpoint_id": self.cp["id"]}, "Kim")
        self.denied(404, "handoffs/draft", self.select, "Kim")
        self.denied(404, f"sessions/{self.parent}/send", {"text": "secret"}, "Kim")
        view = self.call("sessions", None, "Kim")
        self.assertNotIn("Private", json.dumps(view))
        self.assertEqual(view["handoffs"][0]["assignee"], "Kim")
        self.assertFalse(view["handoffs"][0]["mine"])
        branch = self.call(
            route + "/continue", dict(CLAUDE, prompt="Try induction"), "Kim"
        )
        self.assertEqual(branch["parent"]["digest"], self.cp["digest"])
        self.assertEqual(branch["harness"], "claude")
        self.assertEqual(branch["status"], "queued")
        files = {f["name"]: f["content"] for f in branch["files"]}
        self.assertEqual(files["research.md"], self.cp["markdown"])
        self.assertIn("A new research brief", files["research.md"])
        self.assertIn("Prove or disprove", files["research.md"])
        self.assertIn("Established for n = 4", files["handoff-transcript.md"])
        self.assertEqual(files["proof.tex"], "Base case proof")
        self.assertNotIn("Private", json.dumps(branch))
        self.denied(
            409,
            route + "/submit",
            {"session_id": branch["id"], "summary": "not done"},
            "Kim",
        )

    def test_parallel_retries_and_branch_confidentiality(self):
        route = self.publish()

        def start(user):
            return self.call(route + "/continue", CLAUDE, user)["id"]

        with ThreadPoolExecutor(3) as pool:
            a, b, c = pool.map(start, ["Kim", "Lee", "Kim"])
        self.assertNotEqual(a, b)
        self.assertEqual(a, c)
        self.denied(
            404, route + "/submit", {"session_id": b, "summary": "borrowed"}, "Kim"
        )
        self.call(route + "/submit", {"session_id": a, "summary": "Kim's draft"}, "Kim")
        visible = self.call("sessions", None, "Lee")["handoffs"][0]
        self.assertEqual(visible["branches"], [{"name": "Lee", "session_id": b}])
        self.assertEqual(visible["contributions"], [])
        self.assertEqual(len(self.call("sessions")["handoffs"][0]["branches"]), 2)
        self.assertEqual(self.call("sessions", None, "Away")["handoffs"], [])
        self.denied(404, f"sessions/{a}/send", {"text": "another branch"}, "Lee")

    def test_revisions_preserve_prior_submission_and_parent(self):
        route = self.publish()
        sid = self.call(route + "/continue", CLAUDE, "Kim")["id"]
        edit = f"sessions/{sid}/file"
        self.call(edit, {"name": "private.md", "content": "Hidden branch file"}, "Kim")
        submit = {"session_id": sid, "summary": "Incomplete"}
        first = self.call(route + "/submit", submit, "Kim")["contributions"][0]
        self.denied(409, route + "/submit", submit, "Kim")
        change = {
            "contribution_id": first["id"],
            "decision": "revise",
            "note": "Please show the induction step.",
        }
        self.denied(403, route + "/review", change, "Lee")
        self.denied(403, route + "/review", change, "Kim")
        self.denied(400, route + "/review", dict(change, note=""))
        self.call(route + "/review", change)
        self.call(edit, {"name": "proof.tex", "content": "Induction"}, "Kim")
        revised = self.call(
            route + "/submit",
            dict(submit, summary="Inductive step", files=["proof.tex"]),
            "Kim",
        )
        prior, current = revised["contributions"]
        self.assertEqual(prior["digest"], first["digest"])
        self.assertEqual(prior["note"], change["note"])
        self.assertEqual(prior["status"], "revise")
        self.call(edit, {"name": "proof.tex", "content": "Subsequent changes"}, "Kim")
        self.assertEqual(len(self.call("sessions")["sessions"][0]["files"]), 2)
        review = dict(
            change, decision="accept", contribution_id=current["id"], note="OK"
        )
        self.call(f"sessions/{self.parent}/send", {"text": "Research running"})
        self.denied(409, route + "/review", review)
        self.call(f"sessions/{self.parent}/stop", {})
        result = self.call(route + "/review", review)
        self.assertEqual(result["contributions"][-1]["status"], "accepted")
        self.denied(409, route + "/review", review)
        self.denied(409, route + "/submit", submit, "Kim")
        board = self.call("sessions")
        self.assertNotIn("Hidden branch file", json.dumps(board))
        self.assertNotIn("Subsequent changes", json.dumps(board))
        parent = board["sessions"][0]
        files = {f["name"]: f["content"] for f in parent["files"]}
        self.assertEqual(files["proof.tex"], "Base case proof")
        self.assertEqual(files[f"contribution-{current['id']}-proof.tex"], "Induction")
        self.assertIn(current["digest"], files[f"contribution-{current['id']}.md"])
        self.assertEqual(parent["messages"][-1]["role"], "system")
        self.assertEqual(board["checkpoints"][0], self.cp)

    def test_repeated_handoff_preserves_selected_prior_brief(self):
        route = self.publish("Kim")
        branch = self.call(route + "/continue", CLAUDE, "Kim")
        private = self.call(
            "handoffs/checkpoints",
            {
                "session_id": branch["id"],
                "title": "Follow-up",
                "markdown": "    second brief\n",
                "files": ["research.md"],
            },
            "Kim",
        )
        self.assertEqual(private["markdown"], "    second brief\n")
        next_handoff = self.call(
            "handoffs",
            {"checkpoint_id": private["id"], "assignee_id": self.members["Lee"]},
            "Kim",
        )
        next_route = "handoffs/" + str(next_handoff["id"])
        second = self.call(next_route + "/continue", CLAUDE, "Lee")
        files = {f["name"]: f["content"] for f in second["files"]}
        self.assertEqual(
            files,
            {"research.md": private["markdown"], "1-research.md": self.cp["markdown"]},
        )
        self.denied(404, next_route + "/continue", CLAUDE)
        self.assertNotIn("proof.tex", [f["name"] for f in second["files"]])

    def test_local_personal_checkpoint_and_no_implicit_files(self):
        db = self.db.with_name("local.db")
        from lab_access import initialize

        initialize(db, shared=False)
        row = tasks(db, "/api/sessions", dict(CLAUDE, title="Local research"))
        cp = tasks(
            db,
            "/api/handoffs/checkpoints",
            dict(session_id=row["id"], markdown="Notes"),
        )
        handoff = tasks(
            db, "/api/handoffs", {"checkpoint_id": cp["id"], "assignee_id": 0}
        )
        second = tasks(db, f"/api/handoffs/{handoff['id']}/continue", CLAUDE)
        self.assertNotEqual(row["id"], second["id"])
        self.assertEqual(second["files"], [{"name": "research.md", "content": "Notes"}])

    def test_validation_revocation_and_tamper_checks(self):
        for extra, status in [
            ({"message_ids": [True]}, 400),
            ({"files": ["proof.tex"] * 2}, 400),
            ({"files": ["missing"]}, 409),
            ({"message_ids": [999]}, 409),
            ({"status": "accepted"}, 400),
        ]:
            self.denied(status, "handoffs/draft", {**self.select, **extra})
        revoke(self.db, self.members["Kim"])
        self.denied(
            404,
            "handoffs",
            {"checkpoint_id": self.cp["id"], "assignee_id": self.members["Kim"]},
        )
        self.publish("Lee")
        with sqlite3.connect(self.db) as db:
            db.execute(
                "UPDATE research_checkpoints SET body=replace(body,'proof.tex','fake.tex')"
            )
        self.denied(409, "sessions", None, "Lee")
        self.assertEqual(self.call("sessions", None, "Away")["handoffs"], [])
