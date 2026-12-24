"""Two Studio clients on a real temporary lab. Only native storage and model calls are fakes."""
import hashlib
import json
import re
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from server import tasks

ROOT = Path(__file__).resolve().parents[1]
PLAN = """**Objective:** Audit the two trial arms.

## Task 1 — Audit counts
**Depends on:** none

Compare the two samples.
- Respect paired observations.
- Report missing data.

**Success criteria:** Show both denominators.

## Task 2 — Synthesize results
**Depends on:** 1

Use the accepted audit.
**Success criteria:** Include the limitation.

## Open questions
This section must stay local.
"""
SENT = "Shared excerpt only"
PRIVATE = "Private notebook marker"
FINDING = "Preliminary estimates are 9/12 and 7/12."
REVISED = "Both denominators are twelve. No independent verification."
STAMP = "2026-02-01T10:00:00Z"


class Client:
    def __init__(self, browser, url, db, token, professor=False):
        self.db, self.token = db, token
        self.me = self.api()["me"]["id"]
        self.calls, self.errors = [], []
        self.vault = dict(revision=0, state=None)
        self.thread = str(uuid4())
        self.notebook = str(uuid4())
        if professor:
            note = dict(id=str(uuid4()), role="note", text=PRIVATE, at=STAMP)
            reply = dict(id=str(uuid4()), role="assistant", text=PLAN, provider="codex", at=STAMP)
            notebook = dict(id=self.notebook, title="Research continuity", updated=STAMP,
                            provider="codex", destination="codex", threads=dict(codex=self.thread),
                            draft="", messages=[note, reply], checkpoint=dict(text=SENT, evidence=[]))
            self.vault["state"] = dict(version=1, current=self.notebook, sessions=[notebook], publications=[])
        self.ctx = browser.new_context(viewport={"width": 1160, "height": 800})
        self.page = p = self.ctx.new_page()
        p.set_default_timeout(4500)
        p.on("pageerror", lambda exc: self.errors.append(str(exc)))
        p.on("request", lambda req: self.errors.append(req.url) if not req.url.startswith("file:") else None)
        p.expose_function("studioBridge", self.bridge)
        p.add_init_script("window.webkit={messageHandlers:{studio:{postMessage:r=>window.studioBridge(r)}}}")
        p.goto(url)
        expect(p.locator("#studio")).to_be_visible()

    def api(self, tail="", payload=None):
        return tasks(self.db, "/api/delegations" + tail, payload, "Bearer " + self.token, True)

    def bridge(self, req):
        self.calls.append(req)
        op = req["action"]
        if op == "load":
            return self.vault
        if op == "save":
            assert req["revision"] == self.vault["revision"]
            self.vault = dict(state=req["state"], revision=req["revision"] + 1)
            return {"revision": self.vault["revision"]}
        if op == "status":
            return dict(linked=True, codex=True, claude=True, python=True)
        if op == "delegations":
            verb = req["op"]
            tail = "" if verb in ("list", "post") else "/" + req["id"]
            if verb not in ("list", "post", "show"):
                tail += "/" + verb
            return self.api(tail, req.get("payload"))
        if op == "contribute":
            task = self.api("/" + req["id"])
            assert task["owner"] == self.me and task["status"] == "running"
            assert task["runProvider"] == "claude" and task["revision"] == req["revision"]
            assert task["remainingSeconds"] > 1 and SENT in req["prompt"]
            return dict(text=FINDING, provider="claude", digest=hashlib.sha256(FINDING.encode()).hexdigest())
        if op == "native":
            assert req["provider"] == "codex" and req["notebook"] == self.notebook
            return dict(text="Synthesis updated.", sessionId=self.thread)
        if op == "checkpoint":
            return dict(sessionId=self.thread, provider="codex", checkpoint=SENT,
                        messageCount=5, evidence=[], history=[])
        raise AssertionError(op)

    def calls_for(self, action):
        return [req for req in self.calls if req["action"] == action]

    def reload(self):
        assert self.page.evaluate("window.flushStudio()")
        self.page.reload()
        expect(self.page.locator("#studio")).to_be_visible()

    def control(self, label):
        self.page.locator("#controls").get_by_role("button", name=label, exact=True).click()

    def task(self, status, title="Audit counts"):
        row = self.page.locator(".inbox-card").filter(has_text=title)
        expect(row.locator(".task-status")).to_have_text(status)
        row.click()
        expect(self.page.locator("#sheet-title")).to_have_text(title)


def exercise(browser, folder):
    local = folder / "offline"
    shutil.copytree(ROOT / "desktop/offline", local)
    shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
    for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
        shutil.copyfile(ROOT / "static" / name, local / name)
    url = (local / "index.html").as_uri()
    db = folder / "board.db"
    prof = Client(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    student = Client(browser, url, db, issue(db, "lab", "Collaborator", "researcher"))
    outsider = issue(db, "lab", "Unassigned", "researcher")
    p, s = prof.page, student.page
    p.click("#delegate")
    cards = p.locator(".task-card")
    expect(cards).to_have_count(2)
    expect(p.get_by_label("Shared context")).to_have_value(SENT)
    for i in range(2):
        card = cards.nth(i)
        card.locator("summary").click()
        card.get_by_label("Contributor").select_option(str(student.me))
        card.get_by_label("Agent").select_option("claude")
        if i:
            expect(card.get_by_label("Wait for Audit counts")).to_be_checked()
        card.locator("summary").click()
    assert not student.api()["tasks"]
    prof.control("Post tasks")
    expect(p.locator(".inbox-card")).to_have_count(2)
    batch = student.api()["tasks"]
    assert sorted(row["status"] for row in batch) == ["blocked", "open"]
    assert not tasks(db, "/api/delegations", None, "Bearer " + outsider, True)["tasks"]
    shared = json.dumps(batch)
    for secret in (PRIVATE, prof.notebook, prof.thread, "This section must stay local."):
        assert secret not in shared
    p.click("#close")
    prof.reload()
    s.click("#inbox")
    student.task("open")
    student.control("Claim task")
    student.task("running")
    student.control("Pause")
    student.task("paused")
    student.control("Resume")
    student.task("running")
    student.control("Run with Claude Code")
    expect(s.get_by_label("Input to agent")).to_have_value(re.compile("Show both denominators"))
    assert not student.calls_for("contribute")
    student.control("Run once")
    expect(s.get_by_label("Findings")).to_have_value(FINDING)
    assert len(student.calls_for("contribute")) == 1
    assert PRIVATE not in student.calls_for("contribute")[0]["prompt"]
    assert not any(t["findings"] for t in prof.api()["tasks"])
    s.get_by_label("Artifact links").fill("https://example.org/experiment")
    student.control("Submit for review")
    expect(s.locator(".task-status.review")).to_have_count(1)
    p.click(".task-strip")
    prof.task("review")
    expect(p.locator("#fields")).to_contain_text(FINDING)
    prof.control("Check with Codex")
    expect(p.get_by_label("Review input")).to_have_value(re.compile("Show both denominators"))
    assert not prof.calls_for("native")
    prof.control("Run review")
    expect(p.locator("#fields")).to_contain_text("Agent review · Codex")
    assert len(prof.calls_for("native")) == 1
    assert PRIVATE not in prof.calls_for("native")[0]["question"]
    assert any(t["status"]=="review" for t in prof.api()["tasks"])
    prof.calls.clear()
    p.get_by_label("Revision request").fill("Clarify the limitation")
    prof.control("Request changes")
    expect(p.locator(".task-status.running")).to_have_count(1)
    assert not prof.calls_for("native")
    student.control("Refresh")
    student.task("running")
    student.control("Return result")
    expect(s.get_by_label("Findings")).to_have_value(FINDING)
    s.get_by_label("Findings").fill(FINDING)
    s.get_by_label("Evidence and limitations").fill(REVISED)
    s.get_by_label("Artifact links").fill("https://example.org/final")
    student.control("Submit for review")
    expect(s.locator(".task-status.review")).to_have_count(1)
    prof.control("Refresh")
    prof.task("review")
    prof.control("Accept result")
    expect(p.locator(".task-status.accepted")).to_have_count(1)
    p.click("#close")
    student.control("Refresh")
    student.task("open", "Synthesize results")
    expect(s.locator("#fields")).to_contain_text(REVISED)
    prof.reload()
    expect(p.locator("#messages")).to_contain_text("Accepted · ready for Codex")
    assert not prof.calls_for("native")
    p.fill("#draft", "What next?")
    p.once("dialog", lambda dialog: dialog.dismiss())
    p.click("#agent")
    expect(p.locator("#draft")).to_have_value("What next?")
    assert not prof.calls_for("native")
    p.once("dialog", lambda dialog: dialog.accept())
    p.click("#agent")
    expect(p.locator("#messages")).to_contain_text("Synthesis updated.")
    request, = prof.calls_for("native")
    assert all(value in request["question"] for value in (FINDING, REVISED, "https://example.org/final", "What next?"))
    assert PRIVATE not in request["question"] and "https://example.org/experiment" not in request["question"]
    prof.reload()
    p.fill("#draft", "Second turn")
    p.click("#agent")
    expect(p.locator("#draft")).to_have_value("")
    assert prof.calls_for("native")[-1]["question"] == "Second turn"
    assert not prof.errors and not student.errors, (prof.errors, student.errors)
    student.ctx.close()
    prof.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, Path(folder))
        finally:
            browser.close()
    print("Two-client Studio delegation, revision, acceptance, dependency and private return passed.")
