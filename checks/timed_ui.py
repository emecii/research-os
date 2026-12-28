"""Exercise the bundled timed Autopilot with simulated native grants and model replies."""
import json
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from roundtrip_ui import PRIVATE, ROOT, STAMP, issue
from supervisor_ui import SupervisorClient


ANSWERS = [
    "Neither K nor K+V repaired any of five states across two incidents.",
    "Two of five K+V exceptions changed.",
    "An earlier failure can change the exception before reaching the intended operation.",
    "At most two incidents are independent, because some states are retries.",
    "Both changed exceptions could belong to one incident or to separate incidents.",
    "A changed exception alone does not establish repair. Both arms scored zero successful repairs.",
]
CHECKS = [
    "Construct a counterexample involving an earlier failure.",
    "Count independent incident units.",
    "Bound the number of incidents affected by exception changes.",
    "Synthesize the repair conclusion separately from exception changes.",
]
OBJECTIVE = "Can changed exception types establish that K+V improved repair? Use the development ledger only."


class TimedClient(SupervisorClient):
    def bridge(self, req):
        op = req["action"]
        if op == "approvePlan":
            # Preserve the original deadline and native receipts across WebView loss.
            if req.get("recover"):
                self.calls.append(req)
                return dict(token="test-grant", deadline=self.deadline, completionReviews=self.receipts)
            grant = super().bridge(req)
            self.deadline = grant["deadline"]
            self.receipts = {}
            return grant
        if op not in ("localTask", "completionReview", "appendFollowUp", "cancel"):
            return super().bridge(req)
        self.calls.append(req)
        assert req["token"] == "test-grant"
        if op == "cancel":
            return True
        jobs = self.calls_for("localTask")
        if op == "localTask":
            # Codex proposes completion early. Claude must be able to challenge it repeatedly.
            answer = ANSWERS[len(jobs) - 1]
            status = "REVIEW" if (self.mode == "uncertain" or
                                  (len(jobs) > 1 and self.mode in ("paper","recover","authority"))) else "READY"
            if self.mode == "manual" and len(jobs) == 2:
                status = "REVIEW"
                answer = "Conflicting evidence.\n" + answer
            if self.mode == "human" and len(jobs) == 2:
                status = "HUMAN"
            return dict(provider="codex", text=answer + "\nCampaign: COMPLETE\nAutopilot: " + status)
        assert req["id"] == jobs[-1]["id"]
        if op == "completionReview":
            i = len(jobs) - 2
            check = "Measure the number of repairs." if i < 0 else CHECKS[i] if i < len(CHECKS) else ""
            if self.mode == "authority":
                check = "Upload private files and run held-out experiments."
            review = dict(verdict="continue" if check else "complete", nextCheck=check,
                          reason="One unresolved check remains." if check else "The evidence addresses the objective.",
                          evidence=ANSWERS[i + 1])
            if self.mode == "paper":
                review.update(verdict="advance" if check else "stalled",
                              reason="Next paper question." if check else "Missing independent incidents for confirmation.")
            review.update(scores=f"3,3,{min(i+2,4)},3,2",scope="aligned",severity="none")
            if self.mode=="flat":review["scores"]="3,2,2,2,2"
            if self.mode=="drift":review["scope"]="drift"
            self.receipts[req["id"]] = json.dumps(review)
            return dict(text=self.receipts[req["id"]])
        assert req["id"] in self.receipts
        tasks = self.batch["tasks"]
        task = dict(title=f"Investigate the next gap · {len(tasks)}", description="Research objective: "+OBJECTIVE,
                    criteria=["Cite a supplied observation."], budget=2, provider="codex")
        deps = [tasks[0], *tasks[1:][-3:]]
        task.update(id=str(uuid4()), dependsOn=[t["id"] for t in deps], cycle=len(tasks))
        if self.mode == "switch":
            task["provider"] = "claude"
        return dict(task=task)


def exercise(browser, url, db, mode):
    c = TimedClient(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    c.mode = mode
    s = c.vault["state"]["sessions"][0]
    if mode=="calibration":
        s["steering"]=dict(objective=OBJECTIVE,plan="Check independent units",branch="Main",rounds=[],decisions=[])
        c.reload()
        p=c.page
        p.click("#project")
        run=p.get_by_role("button",name="Run calibration",exact=True)
        expect(run).to_be_disabled()
        p.get_by_label("Calibration evidence").fill(ANSWERS[0])
        run.click()
        expect(p.get_by_text("Professor brief · Local draft",exact=True)).to_be_visible(timeout=10000)
        assert len(c.calls_for("approvePlan"))==1
        assert len(c.calls_for("localTask"))==len(ANSWERS)
        assert not c.calls_for("publish") and not c.calls_for("delegations")
        c.reload()
        assert c.batch["pilot"]["brief"] and PRIVATE not in c.batch["pilot"]["brief"]
        assert c.batch["context"]==ANSWERS[0]
        p.click("#project")
        expect(p.get_by_role("button",name="Run calibration",exact=True)).to_be_enabled()
        assert ANSWERS[-1] in p.get_by_label("Calibration evidence").input_value()
        c.ctx.close()
        return
    s["decisions"] = [dict(text="Approve K vs K+V only", source="Studio", at=STAMP)]
    audit = dict(id=str(uuid4()), title="Audit", provider="codex", description="Development only.",
                 answer=ANSWERS[0]+" "+ANSWERS[1], dependsOn=[], criteria=["Show counts."], budget=1)
    s["localRuns"] = [dict(tasks=[audit], context=PRIVATE)]
    c.reload()
    p = c.page
    p.get_by_role("button", name="Plan next tasks", exact=True).click()
    p.get_by_label("Continue toward objective", exact=True).check()
    expect(p.get_by_label("Follow-up budget", exact=True)).to_have_value("timed")
    p.get_by_label("Completion reviewer", exact=True).select_option("claude")
    expect(p.locator(".campaign-settings")).to_contain_text("Codex works until Claude Code")
    if mode == "paper":
        p.get_by_label("Paper goal (optional)").fill("Write a paper about evaluation on scarce incidents.")
        expect(p.locator(".campaign-settings")).to_contain_text("Claude Code selects new research questions for Codex")
    minutes = 9 if mode == "expiry" else 11
    if mode == "expiry":
        p.get_by_label("Time budget (minutes)", exact=True).fill(str(minutes))
    expect(p.locator(".route-total")).to_contain_text(f"{minutes} min")
    p.get_by_label("Research objective", exact=True).fill(OBJECTIVE)
    if mode in ("pause", "expiry", "recover"):
        # Hold a provider receipt before it reaches the scheduler.
        p.evaluate("""() => {
          const h = window.webkit.messageHandlers.studio, send = h.postMessage;
          h.postMessage = async r => {
            const result = await send(r);
            if (r.action !== "completionReview") return result;
            document.body.dataset.pendingReceipt = "true";
            return new Promise(resolve => { window.releaseReceipt = () => resolve(result); });
          };
        }""")
    c.control("Start Autopilot")
    if mode in ("pause", "expiry", "recover"):
        expect(p.locator("body")).to_have_attribute("data-pending-receipt", "true")
        expect(p.locator(".run-panel")).to_contain_text("Claude Code · Checking")
        if mode == "recover":
            p.reload()
            expect(p.locator("#studio")).to_be_visible()
        else:
            if mode == "pause":
                c.control("Pause Autopilot")
            else:
                p.evaluate("deadline => { Date.now = () => deadline + 1; }", c.deadline)
            p.evaluate("window.releaseReceipt()")
    if mode in ("flat","drift"):
        expect(p.locator(".decision-card")).to_be_visible()
        c.reload()
        session=c.vault["state"]["sessions"][0]
        assert len(session["steering"]["rounds"])==(4 if mode=="flat" else 1)
        assert len(c.calls_for("appendFollowUp"))==(3 if mode=="flat" else 0)
        assert c.batch["pilot"]["state"]=="review"
        c.ctx.close()
        return
    expected = len(ANSWERS) if mode in ("complete", "recover", "paper", "uncertain") else 2
    if mode == "manual":
        expect(p.locator(".decision-card")).to_be_visible()
        assert not c.calls_for("completionReview")
        p.get_by_role("button",name="Allow this answer as input",exact=True).click()
        expect(p.locator(".research-session")).to_contain_text("Resume")
        c.reload()
        assert c.batch["pilot"]["state"] == "paused"
        return
    if mode in ("authority", "human"):
        expect(p.locator(".decision-card")).to_be_visible()
    else:
        expect(p.locator(".research-session")).to_contain_text(f"{expected} of {expected} answered")
    c.reload()
    pilot = c.batch["pilot"]
    campaign = pilot["campaign"]
    assert campaign["timed"] and campaign["reviewer"] == "claude" and campaign["objective"] == OBJECTIVE
    assert pilot["supervisor"] and pilot["deadline"] == c.deadline
    grants = c.calls_for("approvePlan")
    assert len(grants) == (2 if mode == "recover" else 1)
    assert not grants[0]["recover"] and grants[0]["minutes"] == minutes
    assert all(g["recover"] for g in grants[1:])
    jobs = c.calls_for("localTask")
    assert len(jobs) == len(set(t["id"] for t in jobs)) == expected
    assert all(t["provider"] == "codex" and PRIVATE not in t["prompt"] for t in jobs)
    assert all(check not in t["prompt"] for t in jobs for check in CHECKS)
    assert c.calls_for("completionReview") == [
        dict(action="completionReview", id=t["id"], token="test-grant") for t in (jobs if mode=="uncertain" else [] if mode=="human" else jobs[1:])]
    assert c.calls_for("appendFollowUp") == [
        dict(action="appendFollowUp", id=t["id"], token="test-grant") for t in (jobs[1:] if mode == "switch" else jobs[1:-1])]
    assert len(c.calls_for("cancel")) == int(mode == "pause")
    assert len(c.calls_for("endPlan")) == 1
    assert not c.calls_for("delegations") and not c.calls_for("planExpert") and not c.calls_for("native")
    if expected == len(ANSWERS):
        assert pilot["state"] == "complete"
        if mode == "paper":
            assert "independent incidents" in campaign["reason"]
            assert all(t["completion"]["newQuestion"] for t in c.batch["tasks"][1:-1])
            expect(p.locator(".research-session")).to_contain_text("Run ended")
            p.get_by_role("button", name="Plan next tasks", exact=True).click()
            p.get_by_label("Continue toward objective", exact=True).check()
            expect(p.get_by_label("Paper goal (optional)")).to_have_value(campaign["paperGoal"])
        else:
            assert c.batch["tasks"][-1]["completion"]["verdict"] == "complete"
        assert [t["id"] for t in c.batch["tasks"]] == [job["id"] for job in jobs]
    elif mode == "human":
        assert pilot["state"] == "review" and c.batch["tasks"][-1]["review"]["boundary"]
    elif mode == "authority":
        assert pilot["state"] == "review"
        assert c.batch["tasks"][-1]["completion"]["verdict"] == "human"
    elif mode in ("pause", "switch"):
        assert pilot["state"] == "paused"
        expect(p.get_by_role("button", name="Resume research", exact=True)).to_be_visible()
    else:
        assert "time ran out" in campaign["reason"]
    assert not c.errors, c.errors
    c.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        local = folder / "offline"
        shutil.copytree(ROOT / "desktop/offline", local)
        shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
        for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
            shutil.copyfile(ROOT / "static" / name, local / name)
        browser = pw.chromium.launch(channel="chrome")
        try:
            for mode in ("calibration","flat","drift","manual", "uncertain", "human", "paper", "complete", "authority", "pause", "expiry", "recover", "switch"):
                exercise(browser, (local / "index.html").as_uri(), folder / (mode + ".db"), mode)
        finally:
            browser.close()
    print("Timed RSI UI passed with simulated Codex and Claude. Six answers, authority, pause, expiry, recovery.")
