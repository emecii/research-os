"""RSI development-only campaign. No live providers, native grants, or lab."""
import json
from pathlib import Path
from uuid import uuid4
import shutil
import tempfile

from playwright.sync_api import sync_playwright, expect
from roundtrip_ui import Client, ROOT, issue, PRIVATE, STAMP


class Runner(Client):
    def bridge(self, req):
        if req["action"] == "completionReview":
            self.calls.append(req)
            i = len(self.calls_for("completionReview"))
            check = ["Check if retries share an incident and input.",
                     "Summarize whether any repair was observed in either arm."][i-1]
            return dict(text=json.dumps(dict(verdict="continue", scores="3,2,2,2,2",scope="aligned",severity="major", evidence=self.replies[i].splitlines()[0],
                reason="A dependency-aware synthesis is still possible.", nextCheck=check)))
        if req["action"] == "localTask":
            self.calls.append(req)
            assert req["token"] == "test-grant"
            assert PRIVATE not in req["prompt"] and "0/5" in req["prompt"]
            n = len(self.calls_for("localTask"))
            if n > 1:
                assert "Check paired units" in req["prompt"] and "Paired ledger" in req["prompt"]
            return dict(provider="codex", text=self.replies[n-1])
        return super().bridge(req)


def exercise(browser, url, db, outcome):
    c = Runner(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    c.replies = ["Paired ledger shows 0/5 for both.\nAutopilot: READY",
                 "Five states map to two incidents.\nCampaign: ADVANCE\nAutopilot: READY",
                 "Retries within incidents share inputs.\nCampaign: ADVANCE\nAutopilot: READY",
                 "No observed repairs in either arm.\nCampaign: COMPLETE\nAutopilot: READY"]
    if outcome == "repeat":
        c.replies[1] = c.replies[0]
    if outcome == "human":
        c.replies[1] = "Need approval to expand the dataset.\nAutopilot: HUMAN"
    s = c.vault["state"]["sessions"][0]
    s["decisions"] = [dict(text="Approve K vs K+V only", source="Studio", at=STAMP)]
    task = dict(id=str(uuid4()), title="Audit", provider="codex", description="Development only.",
                answer="K and K+V repaired 0/5 states.", dependsOn=[], criteria=["Show counts."], budget=2)
    s["localRuns"] = [dict(tasks=[task], context=PRIVATE)]
    c.reload()
    p=c.page
    p.get_by_role("button", name="Plan next tasks", exact=True).click()
    p.get_by_label("Continue toward objective", exact=True).check()
    p.get_by_label("Research objective", exact=True).fill("Check paired units")
    short=outcome=="synthesis"
    p.get_by_label("Follow-up budget", exact=True).select_option("1" if short else "3")
    expect(p.locator(".route-total")).to_contain_text("7 min" if short else "11 min")
    c.control("Start Autopilot")
    expect(p.locator(".research-session")).to_contain_text(
        {"complete":"4 of 4 answered", "synthesis":"2 of 2 answered", "repeat":"2 of 2 answered", "human":"Decision needed"}[outcome])
    c.reload()
    batch=c.vault["state"]["sessions"][0]["localRuns"][0]
    grant, = c.calls_for("approvePlan")
    assert grant["minutes"] == (7 if short else 11)
    assert len(grant["remaining"]) == (2 if short else 4)
    assert bool(grant.get("supervisor")) == (not short)
    assert len(c.calls_for("endPlan")) == 1 and len(c.calls_for("localTask")) == (4 if outcome=="complete" else 2)
    assert len(c.calls_for("completionReview")) == (2 if outcome=="complete" else 0)
    if outcome=="repeat":
        assert len(batch["pilot"]["campaign"]["skipped"]) == 2
    if outcome=="human":
        assert batch["pilot"]["state"] == "review" and not batch["tasks"][2].get("answer")
    p.locator(".research-session").get_by_role("button", name="Research timeline").click()
    timeline = p.locator(".research-history")
    expect(timeline).to_contain_text("Check paired units")
    timeline.get_by_text("Decisions ·", exact=False).first.click()
    expect(timeline).to_contain_text("Continued within scope")
    timeline.get_by_text("Activity log", exact=True).click()
    expect(timeline.locator('[role="log"]')).to_contain_text("Answer returned")
    assert PRIVATE not in timeline.inner_text()
    if outcome=="human":
        expect(timeline).to_contain_text("Requested your judgment")
        c.control("Open local tasks")
        expect(p.locator(".decision-card")).to_contain_text("Need approval to expand the dataset.")
        expect(p.locator(".decision-card")).to_contain_text("Keep current limits")
    if outcome=="repeat":
        expect(timeline).to_contain_text("2 unused follow-up slots")
    if outcome=="complete":
        expect(timeline).to_contain_text("No observed repairs in either arm.")
        for width in (560, 1160):
            p.set_viewport_size(dict(width=width,height=800))
            assert p.locator("#sheet").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert not c.errors and not c.calls_for("delegations"), c.errors
    c.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder=Path(tmp)
        local=folder/"offline"
        shutil.copytree(ROOT/"desktop/offline",local)
        shutil.copyfile(ROOT/"desktop/continuation.js",local/"continuation.js")
        for name in ("delegation.js","markdown-it.min.js","katex.min.js","research-text.js","session-import.js"):
            shutil.copyfile(ROOT/"static"/name,local/name)
        browser=pw.chromium.launch(channel="chrome")
        try:
            for outcome in ("complete","repeat","human","synthesis"):
                exercise(browser,(local/"index.html").as_uri(),folder/(outcome+".db"),outcome)
        finally:
            browser.close()
    print("RSI campaign completed, stopped for repetition, and paused for human authority under one grant each.")
