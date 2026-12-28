"""Two Studio clients on a real temporary lab. Only native storage and model calls are fakes."""
import hashlib
import json
import re
from pathlib import Path
import shutil
import tempfile
import time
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
        self.remembered, self.cancel_login = False, False
        self.vault = dict(revision=0, state=None)
        self.chat_blocked = set()
        self.return_on_load = None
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
            # A late checkpoint save from the previous page can overwrite a
            # return injected before reload. Stage it at the next vault read.
            if self.return_on_load is not None:
                self.vault["state"]["sessions"][0]["returns"] = [self.return_on_load]
                self.return_on_load = None
            return self.vault
        if op == "save":
            assert req["revision"] == self.vault["revision"]
            self.vault = dict(state=req["state"], revision=req["revision"] + 1)
            return {"revision": self.vault["revision"]}
        if op == "status":
            return dict(linked=False, remembered=self.remembered, codex=True, claude=True, python=True)
        if op in ("sessionPermissions", "revokeSessionPermission"):
            assert req["notebook"] == self.notebook
            if op == "revokeSessionPermission":
                assert req["provider"] == "codex"
                self.chat_blocked.add(req["provider"])
                return True
            return dict(providers=[] if self.chat_blocked else ["codex"], blocked=sorted(self.chat_blocked))
        if op == "unlink":
            self.remembered = False
            return dict(linked=False, remembered=False)
        if op == "recoverTask":
            return self.recovery
        if op == "resumeWorkspace":
            if self.workspace is None:
                raise RuntimeError("The proposed files changed since the original receipt.")
            return self.workspace
        if op == "showWorkspace":
            return True
        if op == "planTasks":
            payload = json.loads(req["prompt"].split("\n\n")[-1])
            proposed = []
            for row in payload.get("tasks", [dict(number=1, title="Review observations", dependsOn=[])]):
                proposed.append(dict(number=row["number"], title=row["title"], description="Prepared brief",
                                     criteria="Report uncertainty", dependsOn=[4] if row.get("unresolved") else row["dependsOn"], reason="Evidence needed"))
            return dict(provider=req["provider"], text=json.dumps(dict(tasks=proposed)))
        if op == "approvePlan":
            return dict(token="test-grant", deadline=int(time.time()*1000) + req["minutes"]*60_000)
        if op == "endPlan":
            assert req["token"] == "test-grant"
            return True
        if op == "localTask":
            assert req["token"] == "test-grant"
            if len(self.calls_for("localTask")) == 2:
                raise RuntimeError("Provider unavailable")
            return dict(provider=req["provider"], text=FINDING if req["provider"] == "claude" else "Synthesis completed.")
        if op == "delegations":
            if self.cancel_login:
                raise RuntimeError("Sign-in cancelled")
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
            return dict(sessionId=self.thread, provider="codex", checkpoint=SENT, prompt=SENT,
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


def live_progress(browser, url, db):
    prof = Client(browser, url, db, issue(db, "live", "Professor", "lead"), professor=True)
    p = prof.page
    p.evaluate("""() => {
        const bridge=window.webkit.messageHandlers.studio, original=bridge.postMessage;
        window.job=null;
        bridge.postMessage=req=>{
            if (req.action==="localTask") return new Promise((resolve,reject)=>window.job={req,resolve,reject});
            if (req.action==="cancel") { window.job.reject(Error("Stopped")); return true; }
            return original(req);
        };
    }""")
    p.click("#delegate")
    prof.control("Run locally")
    p.wait_for_function("!!window.job")
    expect(p.locator(".run-queue summary").first).to_contain_text("Starting")
    expect(p.locator(".run-queue summary").last).to_contain_text("Waiting for 1")
    p.evaluate("""() => {
        window.studioTaskActivity("unrelated","receiving");
        window.studioTaskActivity(job.req.id,"approved");
        window.studioTaskActivity(job.req.id,"accepted");
    }""")
    expect(p.locator(".run-panel")).to_contain_text("Request accepted")
    expect(p.locator(".run-clock")).to_contain_text("5:00")
    prof.control("Hide progress")
    expect(p.locator("#sheet")).not_to_be_visible()
    expect(p.locator(".run-bar")).to_contain_text("0/2 complete")
    p.fill("#draft", "Draft continues in parallel")
    expect(p.locator("#agent")).to_be_disabled()
    p.evaluate("() => window.studioTaskActivity(job.req.id,'receiving')")
    p.click(".run-bar")
    expect(p.locator(".run-panel")).to_contain_text("Receiving answer")
    p.evaluate("""() => {
        window.firstId=job.req.id;
        job.resolve({text:'First result',provider:job.req.provider});
    }""")
    p.wait_for_function("job.req.id!==firstId")
    p.evaluate("() => window.studioTaskActivity(firstId,'receiving')")
    expect(p.locator(".run-panel")).to_contain_text("1 of 2 complete")
    expect(p.locator(".run-panel")).not_to_contain_text("Receiving answer")
    p.locator(".run-queue summary").first.click()
    expect(p.locator(".run-answer")).to_have_text("First result")
    prof.control("Stop run")
    expect(p.locator(".local-result")).to_have_count(2)
    expect(p.locator(".run-bar")).to_have_count(0)
    expect(p.locator("#draft")).to_have_value("Draft continues in parallel")
    assert not prof.calls_for("delegations") and not prof.errors, prof.errors
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("1 of 2 complete")
    prof.ctx.close()


def workspace_recovery(browser, url, db):
    prof = Client(browser, url, db, issue(db, "workspace", "Professor", "lead"), professor=True)
    p = prof.page
    s = prof.vault["state"]["sessions"][0]
    s["decisions"] = [dict(text="Approve K vs K+V only", source="Prior conversation", at=STAMP)]
    original = ("K+V implementation is blocked. No implementation changes were made. "
                "Completing the implementation requires the development source code, "
                "the specification of V, and an authorized writable workspace. Autopilot: HUMAN")
    task = dict(id=str(uuid4()), title="Implement K+V", provider="codex", budget=3,
                description="Development only.", criteria=["Check each pair."], dependsOn=[],
                answer=original, digest=hashlib.sha256(original.encode()).hexdigest(),
                review=dict(action="human", level=3, reason="Check access."))
    sibling = dict(id=str(uuid4()), title="Audit", provider="claude", budget=3,
                   description="Check evidence", criteria=["Report uncertainty"], dependsOn=[task["id"]])
    s["localRuns"] = [dict(context="", tasks=[task, sibling], pilot=dict(state="review", events=[]))]
    prof.reload()
    p.get_by_role("button", name="Review decision", exact=True).click()
    card = p.locator(".decision-card")
    expect(card).to_contain_text("Resume with project files?")
    expect(p.get_by_text("Allow this answer as input")).to_have_count(0)
    expect(p.get_by_text("Use result", exact=True)).to_have_count(0)
    resume = card.get_by_text("Resume in isolated workspace")
    prof.recovery = dict(cancelled=True)
    p.evaluate("""() => {
        const bridge=window.webkit.messageHandlers.studio, original=bridge.postMessage;
        bridge.postMessage=async req=>{
            if (req.action==="recoverTask") {
                bridge.postMessage=original;
                window.studioWorkspaceActivity(req.id,"executing1");
                await new Promise(resolve=>window.finishPreview=resolve);
            }
            return original(req);
        };
    }""")
    resume.click()
    expect(card.locator('[role="status"]')).to_contain_text("Running generated tests in offline Docker")
    expect(resume).to_be_hidden()
    expect(p.locator(".local-batch > .pilot-history")).to_be_hidden()
    p.evaluate("window.finishPreview()")
    expect(resume).to_be_visible()
    text = "Draft complete in a separate copy."
    prof.recovery = dict(text=text, provider="codex", digest=hashlib.sha256(text.encode()).hexdigest(),
                         workspace="/tmp/copy", manifest="manifest.json", changed=["repair.py"],
                         checks={"status": "Sandbox reported success for 2 generated tests.", "stderr": "2 passed"},
                         sources=[dict(name="repair.py", sha256="a" * 64)])
    resume.click()
    expect(card).to_contain_text("repair.py")
    expect(resume).to_have_count(0)
    req = prof.calls_for("recoverTask")[-1]
    assert req["notebook"] == s["id"] and req["id"] == task["id"] and req["scope"] == "K vs K+V"
    assert original not in str(req)
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]["tasks"][0]
    assert saved["answer"] == text and saved["recoveries"][0]["answer"] == original
    assert saved["recoveries"][0]["review"] == task["review"] and not saved["review"].get("acknowledged")
    prof.reload()
    p.click(".local-strip")
    expect(resume).to_have_count(0)
    expect(p.get_by_text("Resume Autopilot", exact=True)).to_have_count(0)
    expect(card).to_contain_text("Sandbox reported success")
    card.get_by_text("Sandbox log · generated tests").click()
    expect(card).to_contain_text("2 passed")
    card.get_by_text("Original blocked response").click()
    expect(card).to_contain_text(original)
    card.get_by_text("Show isolated files").click()
    card.get_by_text("Allow this answer as input").click()
    expect(p.get_by_text("Resume Autopilot", exact=True)).to_be_visible()
    assert prof.calls_for("showWorkspace")[-1]["id"] == task["id"]
    # A standalone proposal is reviewed on its merits. A wider proposal
    # remains excluded even if it describes the expansion in past tense.
    session = prof.vault["state"]["sessions"][0]
    session["localRuns"] = [dict(context="", tasks=[saved], pilot=dict(state="review", events=[]))]
    prof.reload()
    p.click(".local-strip")
    expect(card.get_by_text("Mark draft reviewed")).to_be_visible()
    saved["answer"] = "Implemented K+V and K+P."
    prof.reload()
    p.get_by_role("button", name="Review decision", exact=True).click()
    assert not prof.calls_for("resumeWorkspace")
    expect(card.get_by_text("Draft scoped replacement")).to_be_visible()
    expect(card.get_by_text("Mark draft reviewed")).to_have_count(0)
    expect(resume).to_have_count(0)
    assert not any(prof.calls_for(a) for a in ("localTask", "approvePlan", "delegations"))
    assert not prof.errors, prof.errors
    prof.ctx.close()


def persistent_session(browser, url, db):
    """Reconnect a build-37 standalone draft, then continue the same conversation."""
    prof = Client(browser, url, db, issue(db, "resume", "Professor", "lead"), professor=True)
    p = prof.page
    notebook = prof.vault["state"]["sessions"][0]
    files = ["bank_paired.py", "test_bank_paired.py"]
    private_code = "def do_not_share(): pass"
    checks = "Sandbox reported success for 9 generated test(s)."
    task = dict(id=str(uuid4()), title="Implement K+V", provider="codex", budget=5,
                description="Development only.", criteria=["Test the feedback boundary."], dependsOn=[],
                answer="Isolated proposal. " + private_code, digest="b"*64,
                recoveries=[dict(answer="Private blocked report")],
                review=dict(action="human", level=3, reason="Review draft."),
                workspace=dict(workspace="/tmp/private-project", manifest="/tmp/private-project/manifest.json",
                               manifestDigest="c"*64, changed=files, at=1750000000000,
                               sources=[dict(name="sensitive_input.py", sha256="a"*64)],
                               checks=dict(status=checks, stderr="Private sandbox output", exit_code=0)))
    # An earlier scoring run may share a program under a different filename.
    # Link by bytes and recheck the receipts, never trust the summary string.
    digest = hashlib.sha256(private_code.encode()).hexdigest()
    task["workspace"]["sources"][0]["sha256"] = digest
    receipt = dict(image_id="docker-id", image_digest="pinned", platform="linux/arm64",
                   input_sha256={"experiment.py": digest}, files=[], stdout="Private run logs",
                   stderr="", exit_code=0, duration_ms=25)
    notebook["experiments"] = [dict(id=str(uuid4()), name="Previous run", at=STAMP,
                                    summary="Untrusted previous summary", result=receipt, replay=receipt,
                                    snapshot=dict(entrypoint="experiment.py", runtime="docker",
                                                  files=[dict(name="experiment.py", content=private_code)]))]
    notebook.update(title="RSI research", draft="What should I do next?",
                    decisions=[dict(text="Approve K vs K+V only", source="Prior conversation", at=STAMP)],
                    localRuns=[dict(context="Confidential batch notes", tasks=[task],
                                    pilot=dict(state="review", events=[]))])
    # An older pending plan must neither take over the current task nor leak
    # into its outgoing context, even when the notebook is opened again.
    older = dict(id=str(uuid4()), title="Prior confidential plan", provider="codex", budget=1,
                 description="Earlier work.", criteria=["Private"], dependsOn=[])
    notebook["localRuns"].append(dict(context="", tasks=[older], pilot=dict(state="paused", events=[])))
    prof.workspace = dict(valid=True, changed=files, checkedAt=int(time.time()*1000))
    prof.reload()
    session = p.locator("#writing .research-session")
    resume = session.get_by_role("button", name="Resume research", exact=True)
    expect(resume).to_be_visible()
    assert not prof.calls_for("resumeWorkspace")
    resume.click()
    expect(p.get_by_text("Mark draft reviewed", exact=True)).to_be_visible()
    p.click("#close")
    expect(resume).to_have_count(0)
    expect(session).to_contain_text("Workspace connected")
    expect(session).to_contain_text(files[0])
    expect(session).to_contain_text("Prior run · Exact replay matched")
    expect(p.locator(".session-checkpoint")).to_contain_text("It did not run the new draft")
    expect(session).not_to_contain_text("Untrusted previous summary")
    expect(p.locator("#draft")).to_have_value(notebook["draft"])
    request, = prof.calls_for("resumeWorkspace")
    assert request == dict(action="resumeWorkspace", notebook=notebook["id"], id=task["id"])
    prof.reload()
    expect(session).to_contain_text("Workspace connected")
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]["tasks"][0]
    assert saved["workspace"]["integrity"]["valid"] and saved["review"] == task["review"]
    assert saved["answer"] == task["answer"] and saved["recoveries"] == task["recoveries"]
    assert not any(prof.calls_for(a) for a in ("native", "recoverTask", "localTask", "approvePlan", "delegations"))
    session.get_by_role("button", name="Review draft", exact=True).click()
    p.get_by_text("Mark draft reviewed", exact=True).click()
    expect(p.get_by_text("Mark draft reviewed", exact=True)).to_have_count(0)
    p.click("#close")
    expect(session).to_contain_text("Plan complete. No tasks are running.")
    session.get_by_role("button", name="Prepare next task").click()
    expect(p.locator(".task-card")).to_have_count(1)
    expect(p.get_by_label("Include shared context")).not_to_be_checked()
    expect(p.get_by_label("Autopilot")).to_be_checked()
    expect(p.locator(".task-card").first).to_contain_text("Plan independent verification")
    brief = p.locator(".task-card").get_by_label("Brief").input_value()
    assert task["title"] in brief and "K vs K+V" in brief
    assert private_code not in brief and PRIVATE not in brief
    p.click("#close")
    expect(p.locator("#draft")).to_have_value(notebook["draft"])
    assert not any(prof.calls_for(a) for a in ("native", "planTasks", "localTask", "approvePlan", "delegations"))
    # The user controls disclosure. Even a successful file check cannot silently
    # share code, logs, credentials, the blocked answer or the local filesystem.
    private = (PRIVATE, private_code, digest, "Private run logs", "Untrusted previous summary", "/tmp/private-project", "Private blocked report",
               "Private sandbox output", "Confidential batch notes", "sensitive_input.py",
               "a"*64, "b"*64, "c"*64, prof.thread, older["title"])
    previews = []
    p.once("dialog", lambda d: (previews.append(d.message), d.dismiss()))
    p.click("#agent")
    expect(p.locator("#draft")).to_have_value(notebook["draft"])
    assert not prof.calls_for("native") and previews
    p.once("dialog", lambda d: d.accept())
    p.click("#agent")
    expect(p.locator("#messages")).to_contain_text("Synthesis updated.")
    sent, = prof.calls_for("native")
    assert sent["notebook"] == prof.notebook and sent["provider"] == "codex"
    assert notebook["draft"] in sent["question"]
    for text in (previews[0], sent["question"]):
        assert all(value in text for value in (task["title"], *files, checks)), text
        assert not any(value in text for value in private), text
        assert not re.search(r"scientifically verified|experiment(?:s)? (?:passed|completed)", text, re.I)
    prof.reload()
    p.fill("#draft", "Follow up on that answer")
    p.click("#agent")
    expect(p.locator("#draft")).to_have_value("")
    assert prof.calls_for("native")[-1]["question"] == "Follow up on that answer"
    # A provider switch receives a fresh, editable local preview. Opening this
    # view cannot call the target provider or expose private workspace files.
    p.select_option("#route", "claude")
    p.fill("#draft", "Check this approach.")
    p.click("#agent")
    expect(p.locator(".handoff-preview")).to_contain_text(files[0])
    preview = p.locator(".handoff-preview").inner_text()
    assert not any(value in preview for value in private)
    assert len(prof.calls_for("native")) == 2
    p.click("#close")
    p.select_option("#route", "codex")
    # A new integrity failure must invalidate the good receipt, persist the
    # failure and preserve the earlier answer. It cannot consume a new turn.
    prof.workspace = None
    session.get_by_role("button", name="Prepare next task").click()
    expect(session).to_contain_text("Workspace unavailable")
    prof.reload()
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]["tasks"][0]
    assert not (saved["workspace"].get("integrity") or {}).get("valid")
    assert saved["answer"] == task["answer"] and saved["review"]["acknowledged"]
    assert len(prof.calls_for("native")) == 2
    assert not any(prof.calls_for(a) for a in ("recoverTask", "localTask", "approvePlan", "delegations"))
    assert not prof.errors, prof.errors
    prof.ctx.close()


def resume_pending(browser, url, db):
    # Running a paused queue still needs a native grant for the remaining work.
    prof = Client(browser, url, db, issue(db, "pending", "Professor", "lead"), professor=True)
    p = prof.page
    s = prof.vault["state"]["sessions"][0]
    first = dict(id=str(uuid4()), title="Audit", provider="codex", description="Count observations.",
                 criteria=["Show counts."], dependsOn=[], budget=3, answer=FINDING, review=dict(action="continue"))
    second = dict(id=str(uuid4()), title="Report", provider="codex", description="Summarize results.",
                  criteria=["State limitations."], dependsOn=[first["id"]], budget=2)
    s["localRuns"] = [dict(context="", tasks=[first, second], pilot=dict(state="paused", events=[], council=False))]
    prof.reload()
    assert not prof.calls_for("approvePlan")
    p.get_by_role("button", name="Resume research", exact=True).click()
    expect(p.locator(".local-result").last).to_contain_text("Synthesis completed.")
    grant, = prof.calls_for("approvePlan")
    assert grant["remaining"] == [second["id"]] and grant["minutes"] == second["budget"]
    assert grant["autopilot"] and not grant["recover"]
    request, = prof.calls_for("localTask")
    assert request["id"] == second["id"] and FINDING in request["prompt"] and PRIVATE not in request["prompt"]
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Autopilot · Complete")
    assert len(prof.calls_for("localTask")) == 1 and not prof.errors, prof.errors
    prof.ctx.close()


def decision_recall(browser, url, db):
    prof = Client(browser, url, db, issue(db, "recall", "Professor", "lead"), professor=True)
    p = prof.page
    s = prof.vault["state"]["sessions"][0]
    s["title"] = "RSI research"
    s["messages"][-1]["text"] = """## Task 1 — Implement K+P, K+V and K+C

Development only. No held-out evaluation.

Success criteria: Compare paired failures.

## Task 2 — Draft an audit
Depends on: 1

Check denominators."""
    prof.reload()
    p.click("#manage")
    p.get_by_text("Research decisions", exact=True).click()
    p.get_by_label("Comparison decision").fill("Approve K vs K+V only")
    p.get_by_label("Source", exact=True).select_option("Prior conversation")
    p.get_by_text("Save decision", exact=True).click()
    expect(p.locator("#fields")).to_contain_text("Current scope · K vs K+V")
    prof.reload()
    p.click("#delegate")
    expect(p.locator(".scope-summary")).to_contain_text("Remembered scope · K vs K+V only")
    expect(p.locator(".task-card").first).to_contain_text("Implement K+V")
    expect(p.locator(".scope-change")).to_contain_text("Removed K+P, K+C")
    expect(p.locator(".task-card").first.locator("textarea").first).to_have_value(re.compile("No held-out evaluation"))
    p.locator(".task-card summary").first.click()
    p.locator(".task-card").first.get_by_label("Title", exact=True).fill("Run K+P")
    prof.control("Run locally")
    expect(p.locator("#problem")).to_contain_text("different comparison")
    assert not prof.calls_for("approvePlan")
    task = dict(id=str(uuid4()), title="Implement K+P, K+V and K+C", provider="codex",
                budget=3, description="Development only. No held-out evaluation.", criteria=["Check each pair."],
                dependsOn=[], answer="Synthetic checks only. K+P, K+V and K+C.",
                review=dict(action="human", reason="Check scope", reviews=[
                    dict(role="method", verdict="challenge", reason="Intervention definitions are provisional.")]))
    sibling = dict(id=str(uuid4()), title="Run development tests", provider="claude", budget=3,
                   description="Draft protocol",criteria=["Report uncertainty"],dependsOn=[task["id"]])
    s = prof.vault["state"]["sessions"][0]
    s["localRuns"] = [dict(context="",tasks=[task,sibling],pilot=dict(state="review",events=[]))]
    prof.reload()
    p.click(".local-strip")
    card = p.locator(".decision-card")
    for phrase in ("Drafted by Codex", "Intervention definitions are provisional", "Task 2 waiting",
                   "Approve K vs K+V only", "Prior conversation"):
        expect(card).to_contain_text(phrase)
    expect(card.get_by_text("Allow this answer as input")).to_have_count(0)
    card.get_by_text("Draft scoped replacement").click()
    expect(p.locator(".task-card")).to_have_count(1)
    expect(p.get_by_label("Include shared context")).not_to_be_checked()
    expect(p.locator(".task-card").first).to_contain_text("Implement K+V")
    assert not any(prof.calls_for(a) for a in ("localTask","planExpert","planTasks","delegations","approvePlan"))
    assert "acknowledged" not in s["localRuns"][0]["tasks"][0]["review"]
    assert not prof.errors, prof.errors
    prof.ctx.close()


def autopilot(browser, url, db):
    prof = Client(browser, url, db, issue(db, "pilot", "Professor", "lead"), professor=True)
    p = prof.page
    # Pause at the second task, then destroy the whole page. The vault must hold
    # the first answer and the native bridge must authorize a recovery, not a reset.
    p.evaluate("""() => {
        const bridge=window.webkit.messageHandlers.studio, original=bridge.postMessage;
        window.turns=0;
        window.roles=[];
        bridge.postMessage=async req=>{
            if (req.action==="approvePlan") {
                window.grant=req;
                return {token:"temporary-grant",deadline:Date.now()+600000};
            }
            if (req.action==="localTask") {
                window.turns++;
                if (window.turns===1) throw Error("network interrupted");
                if (window.turns===2) return {text:"Conflicting evidence. Check the two observations.",provider:req.provider};
                return new Promise(()=>{});
            }
            if (req.action==="planExpert") {
                window.roles.push(req.role);
                return {text:JSON.stringify({verdict:"continue",reason:"Proceed with caution."})};
            }
            return original(req);
        };
    }""")
    p.click("#delegate")
    expect(p.get_by_label("Expert Council")).not_to_be_visible()
    p.get_by_label("Autopilot").check()
    p.get_by_label("Expert Council").check()
    prof.control("Start Autopilot")
    p.wait_for_function("() => window.turns===3")
    expect(p.locator(".run-panel")).to_contain_text("1 of 2 answered")
    grant = p.evaluate("window.grant")
    assert grant["autopilot"] and grant["council"] and not grant["recover"]
    assert p.evaluate("window.roles") == ["method", "evidence", "challenge"]
    assert "temporary-grant" not in json.dumps(prof.vault)
    batch = prof.vault["state"]["sessions"][0]["localRuns"][0]
    assert batch["pilot"]["state"] == "running"
    assert len(batch["tasks"][0]["review"]["reviews"]) == 3
    assert "Retrying once" in str(batch["pilot"]["events"])
    p.add_init_script("""{
        const install=()=>{
            const bridge=window.webkit.messageHandlers.studio, original=bridge.postMessage;
            window.inputs=[];
            bridge.postMessage=async req=>{
                if (req.action==="approvePlan") {
                    window.recovery=req;
                    return {token:"test-grant",deadline:window.initialDeadline};
                }
                if (req.action==="load") {
                    const vault=await original(req);
                    window.initialDeadline=vault.state.sessions[0].localRuns[0].pilot.deadline;
                    window.holdSibling=vault.state.sessions[0].localRuns[0].pilot.events.at(-1).message==="hold sibling";
                    return vault;
                }
                if (req.action==="localTask") {
                    window.inputs.push(req);
                    if(window.holdSibling && window.inputs.length===1)
                        return new Promise(resolve=>window.finishSibling=()=>resolve({text:"Sibling done.",provider:req.provider}));
                    return {text:"I need your approval to expand the budget.",provider:req.provider};
                }
                return original(req);
            };
        };
        document.addEventListener("readystatechange",()=>{if(document.readyState==="interactive") install()});
    }""")
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Decision needed")
    expect(p.locator("#writing .decision-link")).to_be_visible()
    recovery = p.evaluate("window.recovery")
    assert recovery["recover"] and recovery["remaining"] == grant["remaining"][1:]
    resumed, = p.evaluate("window.inputs")
    assert resumed["id"] == grant["remaining"][1] and "Conflicting evidence" in resumed["prompt"]
    assert PRIVATE not in resumed["prompt"]
    p.click(".local-strip")
    expect(p.locator(".local-result").last).to_contain_text("Your decision needed")
    brief = p.locator(".decision-card")
    expect(brief).to_contain_text("additional resources")
    expect(brief).to_contain_text("I need your approval to expand the budget.")
    expect(brief.get_by_role("button", name="Allow this answer as input")).to_have_count(0)
    brief.get_by_role("button", name="Keep current limits").click()
    expect(brief).to_contain_text("Limits unchanged")
    prof.reload()
    assert not p.evaluate("window.inputs") and not prof.calls_for("delegations")
    batch = prof.vault["state"]["sessions"][0]["localRuns"][0]
    expect(p.locator(".local-strip")).to_contain_text("On hold")
    assert "acknowledged" not in batch["tasks"][1]["review"]
    assert [(row["actor"],row["action"]) for row in batch["pilot"]["decisions"]][-3:] == [
        ("Expert Council","continue"), ("Studio","human"), ("You","hold")]
    p.click(".local-strip")
    p.get_by_text("Reconsider", exact=True).click()
    p.get_by_text("Draft an alternative", exact=True).click()
    expect(p.locator(".task-card")).to_have_count(1)
    expect(p.get_by_label("Include shared context")).not_to_be_checked()
    assert not p.evaluate("window.inputs") and not prof.calls_for("delegations")
    p.click("#close")
    # No provider calls when an interrupted review needs human attention.
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["pilot"]["state"] = "running"
    saved["tasks"][0]["review"] = {"action": "pending"}
    del saved["tasks"][1]["answer"], saved["tasks"][1]["review"]
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Decision needed")
    assert not p.evaluate("window.inputs") and not p.evaluate("window.recovery")
    # A sibling may proceed without inheriting a disputed result.
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["pilot"]["state"] = "running"
    independent = dict(saved["tasks"][1],id=str(uuid4()),dependsOn=[],title="Independent check")
    saved["tasks"].append(independent)
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Decision needed")
    sent, = p.evaluate("window.inputs")
    assert sent["id"] == independent["id"] and "Conflicting evidence" not in sent["prompt"]
    prof.vault["state"]["sessions"][0]["localRuns"][0]["tasks"].pop()
    # The decision is actionable while independent work is in flight.
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["pilot"]["state"] = "running"
    saved["tasks"][0]["review"] = {"action":"human","reason":"Review needed",
        "reviews":[{"role":"challenge","verdict":"challenge","reason":"No held-out data was checked."}]}
    saved["tasks"].append(independent)
    saved["pilot"]["events"].append({"message":"hold sibling"})
    prof.reload()
    expect(p.locator(".run-bar")).to_contain_text("1 decision needed")
    p.click(".run-bar")
    prompt = p.locator(".decision-card")
    expect(prompt).to_contain_text("No held-out data was checked.")
    expect(prompt).to_contain_text("Task 2 waiting for review")
    expect(p.locator(".run-queue details").first).to_contain_text("Decision needed")
    prompt.get_by_text("Read answer and reviews").click()
    expect(prompt).to_contain_text("Conflicting evidence")
    prompt.get_by_text("Keep on hold").click()
    expect(prompt).to_contain_text("On hold")
    assert len(p.evaluate("window.inputs")) == 1
    prompt.get_by_text("Reconsider").click()
    prompt.get_by_text("Allow this answer as input").click()
    expect(prompt).to_have_count(0)
    expect(p.locator(".run-queue details").first).to_contain_text("Allowed by you")
    p.evaluate("window.finishSibling()")
    p.wait_for_function("()=>window.inputs.length===2")
    assert "Conflicting evidence" in p.evaluate("window.inputs[1].prompt")
    expect(p.locator(".pilot-history").first).to_contain_text("Decision needed")
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["tasks"].pop()
    del saved["tasks"][1]["answer"], saved["tasks"][1]["review"]
    # An expired native response cannot produce a task, even if the UI has
    # a forged 'running' checkpoint. Reopening again must leave it paused.
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["pilot"].update(state="running", deadline=1)
    saved["tasks"][0]["review"] = {"action": "continue"}
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Paused")
    assert not p.evaluate("window.inputs") and p.evaluate("window.recovery.recover")
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Paused")
    assert not p.evaluate("window.recovery")
    assert not prof.errors, prof.errors
    prof.ctx.close()


def local_routes(browser, url, db):
    prof = Client(browser, url, db, issue(db, "routes", "Professor", "lead"), professor=True)
    student = Client(browser, url, db, issue(db, "routes", "Researcher", "researcher"))
    p = prof.page
    p.click("#delegate")
    expect(p.locator(".destination select").first).to_have_value("local")
    cards = p.locator(".task-card")
    expect(cards).to_have_count(2)
    first = cards.first
    first.locator("details > summary").first.click()
    first.get_by_label("Agent").select_option("claude")
    first.get_by_label("Minutes").fill("2")
    first.get_by_label("Brief").fill("Check the error counts against the evidence.")
    expect(first.get_by_label("Contributor")).not_to_be_visible()
    second = cards.last
    second.locator("details > summary").first.click()
    second.locator(".dependency summary").click()
    first.locator(".dependency summary").click()
    second.get_by_label("Wait for Audit counts").check()
    first.get_by_label("Wait for Synthesize results").check()
    prof.control("Run locally")
    expect(p.locator("#problem")).to_contain_text("wait for each other")
    assert not prof.calls_for("localTask")
    first.get_by_label("Wait for Synthesize results").uncheck()
    prof.control("Run locally")
    expect(p.locator(".local-result")).to_have_count(2)
    expect(p.locator(".local-result").first).to_contain_text(FINDING)
    steps = prof.calls_for("localTask")
    assert len(steps) == 2 and steps[0]["provider"] == "claude" and steps[0]["budget"] == 2
    assert steps[1]["provider"] == "codex" and FINDING in steps[1]["prompt"]
    assert SENT in steps[0]["prompt"] and "Check the error counts" in steps[0]["prompt"]
    assert PRIVATE not in json.dumps(steps) and prof.thread not in json.dumps(steps)
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("1 of 2 complete")
    p.click(".local-strip")
    p.get_by_role("button", name="Run remaining tasks").click()
    expect(p.locator(".local-result").last).to_contain_text("Synthesis completed.")
    assert len(prof.calls_for("localTask")) == 3
    p.locator(".local-result").first.get_by_role("button", name="Use result").click()
    expect(p.locator(".local-result").first).to_contain_text("Added to notebook")
    p.click("#close")
    expect(p.locator("#messages")).to_contain_text("Local result · ready for Codex")
    assert set(r["action"] for r in prof.calls) <= {"load", "save", "localTask", "approvePlan", "endPlan"}
    grants = prof.calls_for("approvePlan")
    assert [g["minutes"] for g in grants] == [7, 5]
    assert grants[1]["remaining"] == [steps[1]["id"]]
    assert len(prof.calls_for("endPlan")) == 2
    assert "test-grant" not in json.dumps(prof.vault)
    assert not student.api()["tasks"]
    prof.remembered = True
    p.click("#sync")
    expect(p.locator("#fields")).to_contain_text("Saved in Keychain")
    p.get_by_role("button", name="Disconnect", exact=True).click()
    expect(p.locator("#fields")).to_contain_text("Disconnected")
    assert prof.calls_for("unlink") and not prof.calls_for("link")
    p.click("#close")
    p.set_viewport_size({"width": 520, "height": 680})
    p.click("#delegate")
    first.locator("details > summary").first.click()
    first.get_by_label("Brief").fill("Keep edits when changing destination")
    prof.cancel_login = True
    p.select_option("#route-all", "member")
    first.get_by_text("Choose a lab member…").click()
    expect(p.locator("#problem")).to_contain_text("Sign-in cancelled")
    p.select_option("#route-all", "local")
    expect(p.locator(".destination select").first).to_have_value("local")
    expect(first.get_by_label("Brief")).to_have_value("Keep edits when changing destination")
    prof.cancel_login = False
    p.select_option("#route-all", "agent")
    expect(p.locator(".destination select").first).to_have_value("agent")
    expect(first.get_by_label("Contributor")).not_to_be_visible()
    first.get_by_label("Agent").select_option("claude")
    p.select_option("#route-all", "local")
    expect(first.get_by_label("Agent")).to_have_value("codex")
    p.select_option("#route-all", "agent")
    expect(first.get_by_label("Agent")).to_have_value("claude")
    expect(first.get_by_label("Brief")).to_have_value("Keep edits when changing destination")
    assert p.locator("#sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
    assert not student.api()["tasks"]
    prof.control("Post tasks")
    expect(p.locator(".inbox-card")).to_have_count(2)
    queued = student.api()["tasks"]
    assert all(t["target"] == "agent" and t["assignee"] is None for t in queued)
    assert all(v not in json.dumps(queued) for v in (PRIVATE, FINDING, prof.notebook, prof.thread))
    student.page.click("#inbox")
    student.task("open")
    expect(student.page.locator("#fields")).to_contain_text("Waiting for an opted-in")
    expect(student.page.get_by_role("button", name="Claim task")).to_have_count(0)
    assert not prof.errors and not student.errors, (prof.errors, student.errors)
    student.ctx.close()
    prof.ctx.close()


def extract_plan(browser, url, db):
    prof = Client(browser, url, db, issue(db, "extract", "Professor", "lead"), professor=True)
    p = prof.page
    roadmap = """## 1. Where we are
Status only.

## 2. Actionable research roadmap
### Milestone 1 — Validate existing findings
- [x] Finished annotation
- [ ] Review agreement

### Milestone 2 — Build and test our intervention
| Variant | Description |
|---|---|
| A | Baseline |
| B | Alternative |

### Milestone 3 — Run held-out experiments
- [ ] Freeze protocol

### Milestone 4 — Explore extensions
- [ ] Evaluate options

## 3. Potential paper strategy
Private strategy.
"""
    checklist = """## 4. Immediate execution checklist
I would prioritize five engineering tasks.

| Priority | Task | Dependency |
| --- | --- | --- |
| P0 | Build scoring tool | None |
| P0 | Build identical-state replay infrastructure | None |
| P0 | Implement variants | Replay infrastructure |
| P1 | Run development tests | Above three |
| P1 | Freeze held-out evaluation protocol | Development results. |

Human annotation can proceed in parallel.
"""
    messages = prof.vault["state"]["sessions"][0]["messages"]
    messages.append(dict(messages[-1], id=str(uuid4()), text=roadmap + checklist))
    p.reload()
    p.click("#delegate")
    cards = p.locator(".task-card")
    expect(cards).to_have_count(5)
    expect(cards.first).to_contain_text("Build scoring tool")
    cards.first.locator(".destination select").select_option("member")
    p.get_by_label("Use tasks from").select_option("1")
    expect(cards).to_have_count(4)
    expect(cards.first).to_contain_text("Validate existing findings")
    p.get_by_label("Use tasks from").select_option("0")
    expect(cards.first.locator(".destination select")).to_have_value("member")
    cards.first.locator(".destination select").select_option("local")
    expect(cards.nth(2)).to_contain_text("After 2")
    expect(cards.nth(3)).to_contain_text("After 1, 2, 3")
    expect(cards.last).to_contain_text("After 4")
    cards.last.locator("summary").first.click()
    expect(cards.last.locator(".dependency summary")).to_have_text("Depends on · Run development tests")
    expect(cards.last.get_by_label("Wait for Run development tests")).not_to_be_visible()
    expect(cards.last.locator(".inference-note")).to_contain_text("Development results")
    cards.last.locator(".dependency summary").click()
    expect(cards.last.get_by_label("Wait for Run development tests")).to_be_checked()
    assert all("Private strategy" not in b for b in cards.locator("textarea").evaluate_all("xs=>xs.map(x=>x.value)"))
    assert not prof.calls_for("planTasks")
    cards.first.locator(".destination select").select_option("member")
    p.get_by_role("button", name="Plan with Codex").click()
    expect(p.get_by_label("Use tasks from")).to_have_value("2")
    expect(cards.first.locator(".destination select")).to_have_value("member")
    expect(cards.first.get_by_label("Brief")).to_have_value("Prepared brief")
    expect(cards.last).to_contain_text("After 4")
    req = prof.calls_for("planTasks")[0]
    fifth = json.loads(req["prompt"].split("\n\n")[-1])["tasks"][-1]
    assert fifth["unresolved"] == "Development results." and not fifth["dependsOn"]
    assert all(x not in req["prompt"] for x in [SENT, PRIVATE, "Private strategy", prof.thread, prof.notebook])
    assert not prof.calls_for("localTask") and not prof.calls_for("delegations") and not prof.calls_for("native")
    p.get_by_label("Use tasks from").select_option("0")
    expect(cards.first.get_by_label("Brief")).not_to_have_value("Prepared brief")
    assert p.evaluate("""() => studioPrerequisites([{title:"Run development tests"},
        {title:"Measure development scores"}, {dependency:"Development results"}],2).unresolved""")
    plan = lambda raw: p.evaluate("raw=>studioPlan(raw)", raw)
    milestones = plan(roadmap)["parts"]
    assert len(milestones) == 4 and "Finished annotation" not in milestones[0]
    assert "Alternative" in milestones[1] and "Private strategy" not in milestones[-1]
    assert len(plan("## Next steps\n- [x] Build prototype\n- Run pilot\n- Verify results")["parts"]) == 2
    assert not plan("## Papers\n- A study\n- B study")["structured"]
    assert not plan("## Next steps\n- Neural networks\n- Decision trees")["structured"]
    assert not plan("A single conclusion.")["structured"]
    assert len(plan("\n".join(f"## Task {i} — Review {i}\n- A\n- B" for i in range(1,6)))["parts"]) == 5
    p.select_option("#route-all", "member")
    p.get_by_label("Use tasks from").select_option("1")
    p.get_by_label("Use tasks from").select_option("0")
    prof.control("Post tasks")
    expect(p.locator(".inbox-card")).to_have_count(5)
    posted = prof.api()["tasks"]
    assert len(posted) == 5 and "Validate existing findings" not in json.dumps(posted)
    assert not prof.calls_for("localTask") and not prof.errors, prof.errors
    prof.vault["state"]["sessions"][0]["messages"][-1]["text"] = "Review the observations against the baseline."
    p.reload()
    p.click("#delegate")
    expect(p.get_by_role("button", name="Run locally")).to_be_disabled()
    p.get_by_role("button", name="Plan with Codex").click()
    expect(cards.first.get_by_label("Title")).to_have_value("Review observations")
    expect(cards.first.locator(".destination select")).to_have_value("local")
    assert not prof.calls_for("localTask") and not prof.errors
    prof.ctx.close()


def mixed_routes(browser, url, db):
    prof = Client(browser, url, db, issue(db, "mixed", "Professor", "lead"), professor=True)
    student = Client(browser, url, db, issue(db, "mixed", "Reviewer", "researcher"))
    p = prof.page
    prof.vault["state"]["sessions"][0]["messages"][-1]["text"] = """## Task 1 — Analyze pilot results
Depends on: none
Private pilot observations.

## Task 2 — Verify published benchmarks
Depends on: 1
Check the reported results against the paper.

## Task 3 — Reproduce baseline scores
Depends on: none
Use the published dataset and report the mean score."""
    p.reload()
    p.click("#delegate")
    cards = p.locator(".task-card")
    routes = cards.locator(".destination select")
    expect(routes).to_have_count(3)
    cards.first.locator("> input").uncheck()
    p.select_option("#route-all", "member")
    expect(routes.first).to_have_value("local")
    cards.first.locator("> input").check()
    routes.last.select_option("agent")
    prof.control("Post 2 & run 1 locally")
    expect(p.locator("#problem")).to_contain_text("Keep both on this Mac")
    assert not prof.calls_for("delegations") and not prof.calls_for("localTask")
    second = cards.nth(1)
    second.locator("details > summary").first.click()
    second.locator(".dependency summary").click()
    second.get_by_label("Wait for Analyze pilot results").uncheck()
    second.locator("details > summary").first.click()
    p.get_by_label("Include shared context").uncheck()
    expect(p.locator(".route-context summary")).to_contain_text("excluded")
    for width in (390, 1160):
        p.set_viewport_size({"width": width, "height": 800})
        assert p.locator("#sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
    prof.cancel_login = True
    prof.control("Post 2 & run 1 locally")
    expect(p.locator("#problem")).to_contain_text("Sign-in cancelled")
    assert not prof.calls_for("localTask") and not student.api()["tasks"]
    prof.cancel_login = False
    prof.control("Post 2 & run 1 locally")
    expect(p.locator(".local-result")).to_have_count(1)
    posted = student.api()["tasks"]
    assert sorted(t["target"] for t in posted) == ["agent", "member"]
    runs = prof.calls_for("localTask")
    assert len(runs) == 1 and "Private pilot" in runs[0]["prompt"]
    assert "published dataset" not in runs[0]["prompt"]
    sent = json.dumps(prof.calls_for("delegations"))
    assert SENT not in sent and SENT not in runs[0]["prompt"] and all(x not in sent for x in ("Private pilot", "Analyze pilot", PRIVATE, prof.thread))
    prof.control("View lab posts (2)")
    expect(p.locator(".inbox-card")).to_have_count(2)
    assert not prof.errors, prof.errors
    student.ctx.close()
    prof.ctx.close()


def chat_consent(browser, url, db):
    """Exercise notebook settings and outbound context with synthetic providers."""
    prof = Client(browser, url, db, issue(db, "consent", "Professor", "lead"), professor=True)
    p = prof.page
    dialogs = []

    def send(text):
        p.fill("#draft", text)
        p.click("#agent")
        expect(p.locator("#draft")).to_have_value("")

    def decline(dialog):
        dialogs.append(dialog.message)
        dialog.dismiss()

    def permission_row():
        p.click("#manage")
        p.get_by_role("button", name="Permissions", exact=True).click()
        return p.locator("#session-permissions .permission-provider").filter(has_text="Codex")

    def queue(text, selected_thread):
        prof.return_on_load = dict(id=str(uuid4()), local=True, title="Audit counts", text=text,
                                   provider="codex", sent=False, selectedThread=selected_thread)
        prof.reload()
        expect(p.locator("#outgoing-context")).to_be_visible()

    p.on("dialog", decline)
    assert not prof.calls_for("sessionPermissions")
    send("Plain follow-up")
    assert prof.calls_for("native")[-1]["question"] == "Plain follow-up" and not dialogs
    prof.reload()
    send("Follow up again after reopening")
    assert len(prof.calls_for("native")) == 2 and not dialogs

    queue(FINDING, prof.thread)
    p.locator("#outgoing-context").get_by_role("button", name="Review", exact=True).click()
    expect(p.locator("#fields")).to_contain_text(FINDING)
    expect(p.locator("#fields")).not_to_contain_text(PRIVATE)
    prof.control("Done")
    assert len(prof.calls_for("native")) == 2
    send("Explain the paired difference.")
    sent = prof.calls_for("native")[-1]["question"]
    assert FINDING in sent and PRIVATE not in sent and not dialogs
    prof.reload()
    send("Summarize in one sentence.")
    assert prof.calls_for("native")[-1]["question"] == "Summarize in one sentence."

    queue(REVISED, prof.thread)
    p.locator("#outgoing-context").get_by_role("button", name="Keep local").click()
    expect(p.locator("#outgoing-context")).not_to_be_visible()
    prof.reload()
    send("Plain question without selected evidence")
    assert prof.calls_for("native")[-1]["question"] == "Plain question without selected evidence"
    assert not dialogs

    queue("Private answer from another thread", str(uuid4()))
    before = len(prof.calls_for("native"))
    p.fill("#draft", "Should this be included?")
    p.click("#agent")
    expect(p.locator("#draft")).to_have_value("Should this be included?")
    assert len(dialogs) == 1 and len(prof.calls_for("native")) == before
    p.select_option("#route", "claude")
    p.click("#agent")
    expect(p.locator(".handoff-preview")).to_be_visible()
    assert "Private answer from another thread" not in p.locator(".handoff-preview").inner_text()
    assert not any(r["provider"] == "claude" for r in prof.calls_for("native"))
    p.click("#close")
    p.select_option("#route", "codex")

    row = permission_row()
    expect(row).to_contain_text("Remembered")
    row.get_by_role("button", name="Ask next time", exact=True).click()
    expect(row).to_contain_text("Ask on next send")
    request, = prof.calls_for("revokeSessionPermission")
    assert request == dict(action="revokeSessionPermission", notebook=prof.notebook, provider="codex")
    p.click("#close")
    prof.reload()
    expect(permission_row()).to_contain_text("Ask on next send")
    assert len(prof.calls_for("native")) == before and len(dialogs) == 1
    assert not prof.calls_for("approvePlan") and not prof.calls_for("delegations")
    assert not prof.errors, prof.errors
    prof.ctx.close()


def exercise(browser, folder):
    local = folder / "offline"
    shutil.copytree(ROOT / "desktop/offline", local)
    shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
    for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
        shutil.copyfile(ROOT / "static" / name, local / name)
    url = (local / "index.html").as_uri()
    chat_consent(browser, url, folder / "consent.db")
    workspace_recovery(browser, url, folder / "workspace.db")
    persistent_session(browser, url, folder / "session.db")
    resume_pending(browser, url, folder / "pending.db")
    decision_recall(browser, url, folder / "recall.db")
    autopilot(browser, url, folder / "autopilot.db")
    live_progress(browser, url, folder / "live.db")
    extract_plan(browser, url, folder / "extract.db")
    mixed_routes(browser, url, folder / "mixed.db")
    local_routes(browser, url, folder / "routes.db")
    db = folder / "board.db"
    prof = Client(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    student = Client(browser, url, db, issue(db, "lab", "Collaborator", "researcher"))
    outsider = issue(db, "lab", "Unassigned", "researcher")
    p, s = prof.page, student.page
    p.click("#delegate")
    cards = p.locator(".task-card")
    expect(cards).to_have_count(2)
    expect(p.get_by_label("Shared context", exact=True)).to_have_value(SENT)
    assert not prof.calls_for("delegations")
    p.select_option("#route-all", "member")
    for i in range(2):
        card = cards.nth(i)
        card.locator("details > summary").first.click()
        if not i:
            card.get_by_text("Choose a lab member…").click()
        card.get_by_label("Contributor").select_option(str(student.me))
        card.get_by_label("Agent").select_option("claude")
        if i:
            expect(card.get_by_label("Wait for Audit counts")).to_be_checked()
        card.locator("details > summary").first.click()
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
    previous = len(prof.calls_for("delegations"))
    p.click("#project")
    expect(p.locator(".project-board")).to_contain_text("Collaborator")
    expect(p.locator(".project-board")).to_contain_text("Waiting for Audit counts")
    assert len(prof.calls_for("delegations")) == previous
    p.click("#close")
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
    print("Resume research, private workspace continuity, local restart, cloud agents, delegation and private return passed.")
