"""RSI completion challenges in the bundled UI with only the native bridge simulated."""
import json
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from roundtrip_ui import Client, PRIVATE, ROOT, STAMP, issue


CLAIM = "Two exceptions changed in five paired development states."
COUNTEREXAMPLE = "A different error before the same operation could explain both changes."
NEXT = "Construct a counterexample in which both exceptions change but the failing operation never executes."
REASON = "The draft omits an alternative mechanism for the two exception changes."
CLOSURE = "The counterexample establishes why exception changes alone cannot demonstrate progress."


class SupervisorClient(Client):
    @property
    def batch(self):
        return self.vault["state"]["sessions"][0]["localRuns"][0]

    def bridge(self, req):
        if req["action"] == "approvePlan" and req.get("recover"):
            grant = super().bridge(req)
            lost = self.calls_for("completionReview")[0]
            grant["completionReviews"] = {lost["id"]: self.last_reply if self.mode == "restored" else ""}
            return grant
        if req["action"] == "localTask":
            self.calls.append(req)
            i = len(self.calls_for("localTask"))
            answers = ["Ledger reports 0/5 K and 0/5 K+V repairs across two incidents.",
                       CLAIM + "\nCampaign: COMPLETE",
                       COUNTEREXAMPLE + "\nCampaign: ADVANCE"]
            return dict(provider="codex", text=answers[i - 1] + "\nAutopilot: READY")
        if req["action"] == "completionReview":
            self.calls.append(req)
            if self.mode == "failure":
                raise RuntimeError("Review interrupted")
            if self.mode == "human":
                reply = dict(verdict="human", evidence=CLAIM, nextCheck="",
                             reason="Resolving the remaining question requires access to new incident data.")
            elif len(self.calls_for("completionReview")) == 1:
                reply = dict(verdict="continue", evidence=CLAIM, reason=REASON, nextCheck=NEXT)
            else:
                reply = dict(verdict="complete", evidence=COUNTEREXAMPLE, reason=CLOSURE, nextCheck="")
            reply.update(scores="3,3,2,2,2",scope="aligned",severity="major")
            self.last_reply = json.dumps(reply)
            return dict(text=self.last_reply)
        return super().bridge(req)


def exercise(browser, url, db, mode):
    c = SupervisorClient(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    c.mode = mode
    s = c.vault["state"]["sessions"][0]
    s["decisions"] = [dict(text="Approve K vs K+V only", source="Studio", at=STAMP)]
    audit = dict(id=str(uuid4()), title="Audit", provider="codex", description="Development only.",
                 answer="Both K and K+V repaired 0/5 states. K+V changed 2/5 exception classes.",
                 dependsOn=[], criteria=["Show counts."], budget=1)
    s["localRuns"] = [dict(tasks=[audit], context=PRIVATE)]
    c.reload()
    p = c.page
    p.get_by_role("button", name="Plan next tasks", exact=True).click()
    p.get_by_label("Continue toward objective", exact=True).check()
    p.get_by_label("Follow-up budget", exact=True).select_option("3")
    p.get_by_label("Research objective", exact=True).fill(
        "Do changed exceptions establish progress? Test a hypothetical counterexample.")
    if mode in ("crash", "restored"):
        # The native turn was issued but its result did not reach the window.
        p.evaluate("""() => {
          const h = window.webkit.messageHandlers.studio, send = h.postMessage;
          h.postMessage = async r => {
            const result = await send(r);
            if (r.action !== "completionReview") return result;
            document.body.dataset.lostReview = "true";
            return new Promise(() => {});
          };
        }""")
    c.control("Start Autopilot")
    if mode in ("crash", "restored"):
        expect(p.locator("body")).to_have_attribute("data-lost-review", "true")
        assert c.batch["pilot"]["state"] == "running"
        p.reload()
        expect(p.locator("#studio")).to_be_visible()
    expected = 3 if mode in ("challenge", "restored") else 2
    if mode == "human":
        expect(p.locator(".decision-card")).to_contain_text("new incident data")
        expect(p.locator(".decision-card")).to_contain_text("Keep current limits")
        assert c.batch["pilot"]["state"] == "review"
        assert not c.batch["tasks"][2].get("answer")
    else:
        expect(p.locator(".research-session")).to_contain_text(f"{expected} of {expected} answered")
        assert c.batch["pilot"]["state"] == "complete"
        assert len(c.batch["pilot"]["campaign"]["skipped"]) == 4 - expected
    c.reload()
    grants = c.calls_for("approvePlan")
    assert grants[0]["supervisor"] and grants[0]["minutes"] == 11 and len(grants[0]["remaining"]) == 4
    assert all(g["recover"] for g in grants[1:])
    jobs, reviews = c.calls_for("localTask"), c.calls_for("completionReview")
    assert len(jobs) == expected and len(reviews) == expected - 1
    assert [job["id"] for job in jobs] == grants[0]["remaining"][:expected]
    assert all(job["provider"] == "codex" and PRIVATE not in job["prompt"] and NEXT not in job["prompt"]
               for job in jobs)
    assert reviews == [dict(action="completionReview", token="test-grant", id=job["id"]) for job in jobs[1:]]
    assert not c.calls_for("delegations") and not c.calls_for("planExpert")
    if mode in ("challenge", "restored"):
        assert [r["action"] for r in c.calls if r["action"] in ("localTask", "completionReview")] == [
            "localTask", "localTask", "completionReview", "localTask", "completionReview"]
        assert CLAIM in jobs[2]["prompt"]
        p.locator(".research-session").get_by_role("button", name="Research timeline").click()
        history = p.locator(".research-history")
        cards = history.locator(".supervisor-review")
        expect(cards).to_have_count(2)
        expect(cards.first).to_contain_text("Completion challenged")
        expect(cards.first).to_contain_text(NEXT)
        expect(cards.first).to_contain_text(REASON)
        expect(cards.first.locator("blockquote")).to_have_text(CLAIM)
        expect(cards.last).to_contain_text("Completion accepted")
        expect(cards.last).to_contain_text(CLOSURE)
        expect(cards.last.locator("blockquote")).to_have_text(COUNTEREXAMPLE)
        assert PRIVATE not in history.inner_text()
    elif mode in ("failure", "crash"):
        outcome = c.batch["tasks"][1]["completion"]
        assert outcome["local"] and outcome["verdict"] == "stalled"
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
            for mode in ("challenge", "human", "failure", "crash", "restored"):
                exercise(browser, (local / "index.html").as_uri(), folder / (mode + ".db"), mode)
        finally:
            browser.close()
    print("RSI supervisor passed. Early completion challenged, evidence-based stop, authority hold and interrupted review recovery.")
