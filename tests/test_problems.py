"""Review and challenge gates using distinct lab credentials and real SQLite transactions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from lab_access import Problem, issue
from server import tasks


def uid():
    return str(uuid4())


class ProblemTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "lab.db"
        self.prof = issue(self.db, "lab", "Professor", "lead")
        self.other = issue(self.db, "lab", "Other lead", "lead")
        self.author, self.peer, self.checker, self.judge = [
            issue(self.db, "lab", name, "researcher") for name in ("Author", "Peer", "Checker", "Judge")]
        self.worker = issue(self.db, "lab", "Daemon", "worker")
        self.foreign = issue(self.db, "elsewhere", "Professor", "lead")
        self.problem = dict(id=uid(), title="Audit the pilot", description="Check the counts",
                            criteria=["Report totals", "Show arithmetic"], reviewers=2,
                            requireReproduction=True)
        self.solution = dict(id=uid(), method="human", approach="Hand count", findings="3 of 4",
                             evidence="Successes on trials 1, 2, 4", artifacts=["https://example.org/log"])
        self.review = dict(revision=1, checks=[True, True], reproduction="none", conflictFree=True,
                           comment="Arithmetic matches")
        self.replay = dict(self.review, reproduction="passed", reproductionEvidence="Recount yielded 3/4")
        self.path = "/" + self.problem["id"]
        self.submit = self.path + "/submit"
        self.action = self.path + "/" + self.solution["id"] + "/"

    def call(self, token, suffix="", data=None):
        return tasks(self.db, "/api/problems" + suffix, data, "Bearer " + token, True)

    def reject(self, code, *args):
        with self.assertRaises(Problem) as err:
            self.call(*args)
        self.assertEqual(err.exception.status, code)

    def start(self):
        self.call(self.prof, "", self.problem)
        return self.call(self.author, self.submit, self.solution)["solutions"][0]

    def act(self, token, name, data):
        return self.call(token, self.action + name, data)["solutions"][0]

    def test_project_isolation_and_identity(self):
        self.reject(403, self.worker)
        self.reject(403, self.author, "", self.problem)
        for patch in (dict(reviewers=True), dict(reviewers=4), dict(criteria=[]),
                      dict(criteria=["Check", " check "]), dict(creator=1)):
            self.reject(400, self.prof, "", dict(self.problem, **patch))
        first = self.start()
        self.assertEqual(first["method"], "human")
        self.assertEqual(self.call(self.peer)["problems"][0]["solutions"], [first])
        self.assertEqual(self.call(self.foreign)["problems"], [])
        self.reject(404, self.foreign, self.path)
        self.reject(404, self.foreign, self.action + "review", self.review)
        self.reject(409, self.prof, "", self.problem)
        self.reject(403, self.prof, self.submit, self.solution)
        self.reject(403, self.peer, self.submit, dict(self.solution, revision=1))
        self.reject(409, self.author, self.submit, dict(self.solution, id=uid()))
        self.reject(403, self.prof, self.action + "challenge", dict(revision=1, comment="Question"))
        self.reject(403, self.author, self.action + "challenge", dict(revision=1, comment="Question"))

    def test_competitors_and_conflicts(self):
        self.start()
        assisted = dict(self.solution, id=uid(), method="assisted")
        self.reject(400, self.peer, self.submit, assisted)
        for url in ("file:///tmp/report", "http://example.org", "https://a:b@example.org"):
            self.reject(400, self.peer, self.submit, dict(self.solution, id=uid(), artifacts=[url]))
        new = self.call(self.peer, self.submit, dict(assisted, aiTool="Claude"))["solutions"]
        self.assertEqual(len(new), 2)
        for who in (self.author, self.prof, self.peer):
            self.reject(403, who, self.action + "review", self.review)
        for patch in (dict(conflictFree=False), dict(checks=[True]), dict(checks=[True, 1]),
                      dict(reproduction="passed"), dict(reviewer=0)):
            self.reject(400, self.checker, self.action + "review", dict(self.review, **patch))
        self.act(self.checker, "review", self.review)
        self.reject(409, self.checker, self.action + "review", self.review)
        self.reject(403, self.checker, self.submit, dict(self.solution, id=uid()))

    def test_revisions_are_immutable_and_votes_do_not_transfer(self):
        self.start()
        failed = self.act(self.checker, "review", dict(self.review, checks=[True, False]))
        self.assertEqual(failed["status"], "changes")
        self.act(self.peer, "review", self.replay)
        self.reject(409, self.prof, self.action + "accept", dict(revision=1))
        revised = dict(self.solution, revision=1, method="agent", aiTool="Codex", evidence="1+1+0+1=3")
        second = self.call(self.author, self.submit, revised)["solutions"][0]
        self.assertEqual(second["revision"], 2)
        self.assertNotEqual(second["sha256"], failed["sha256"])
        self.assertEqual(second["history"][0]["evidence"], self.solution["evidence"])
        self.assertEqual(len(second["history"][0]["reviews"]), 2)
        self.assertEqual(second["reviews"], [])
        self.reject(409, self.author, self.submit, revised)
        self.reject(409, self.judge, self.action + "review", self.review)
        self.reject(403, self.checker, self.submit, dict(self.solution, id=uid()))
        self.reject(409, self.prof, self.action + "accept", dict(revision=2))
        bad = self.act(self.peer, "review", dict(self.replay, revision=2, reproduction="failed"))
        self.assertEqual(bad["status"], "changes")

    def test_review_quorum_challenge_and_retraction(self):
        self.start()
        self.act(self.peer, "review", self.review)
        self.act(self.checker, "review", self.review)
        self.reject(409, self.prof, self.action + "accept", dict(revision=1))
        self.assertEqual(self.act(self.judge, "review", self.replay)["status"], "ready")
        self.reject(403, self.other, self.action + "accept", dict(revision=1))
        question = dict(revision=1, comment="Is trial four duplicated?")
        opened = self.act(self.peer, "challenge", question)
        self.assertEqual(opened["status"], "challenged")
        self.reject(409, self.prof, self.action + "accept", dict(revision=1))
        resolved = dict(revision=1, comment="Distinct trial ID", challengeId=opened["challenges"][0]["id"])
        self.reject(403, self.other, self.action + "resolve", resolved)
        self.assertEqual(self.act(self.prof, "resolve", resolved)["status"], "ready")
        self.reject(409, self.prof, self.action + "resolve", resolved)
        accepted = self.act(self.prof, "accept", dict(revision=1))
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(accepted["acceptance"]["sha256"], accepted["sha256"])
        self.reject(409, self.author, self.submit, dict(self.solution, revision=1))
        disputed = self.act(self.checker, "challenge", dict(question, comment="Missing control"))
        self.assertEqual(disputed["status"], "challenged")
        revoked = self.act(self.prof, "resolve", dict(resolved, uphold=True, comment="Add control",
                           challengeId=disputed["challenges"][-1]["id"]))
        self.assertEqual(revoked["status"], "changes")
        self.assertIsNone(revoked["acceptance"])
        self.assertEqual(revoked["challenges"][-1]["resolution"]["revokedAcceptance"], accepted["acceptance"])
        self.reject(409, self.prof, self.action + "accept", dict(revision=1))

    def test_concurrent_reviews_are_not_lost(self):
        self.problem["requireReproduction"] = False
        self.start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda t: self.act(t, "review", self.review), [self.checker, self.peer]))
        self.assertEqual(self.act(self.prof, "accept", dict(revision=1))["status"], "accepted")
