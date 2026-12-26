"""M44. Interrupt one RSI branch, finish an independent branch and resume safely."""
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from roundtrip_ui import Client, ROOT, PRIVATE, issue


class Runner(Client):
    def bridge(self, req):
        if req["action"] != "localTask":
            return super().bridge(req)
        self.calls.append(req)
        assert req["token"] == "test-grant"
        if req["id"] == self.audit and self.failure:
            raise RuntimeError(self.failure)
        return dict(provider=req["provider"], text="Reported " + req["id"] + ". Shall I continue?")


def exercise(browser, url, db):
    prof = Runner(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    p = prof.page
    def job(title, *dependencies):
        return dict(id=str(uuid4()), title=title, provider="codex", description=title,
                    criteria=["Show the denominator."], dependsOn=list(dependencies), budget=1)
    audit = job("Audit K versus K+V on five development failures")
    prof.audit = audit["id"]
    report = job("Summarize the audit", prof.audit)
    sources = job("Check the two incident identifiers")
    independent = job("List duplicate identifiers", sources["id"])
    tasks = [audit, report, sources, independent]
    def batch():
        return prof.vault["state"]["sessions"][0]["localRuns"][0]
    def sent():
        return [r["id"] for r in prof.calls_for("localTask")]
    prof.vault["state"]["sessions"][0]["localRuns"] = [
        dict(context="", tasks=tasks, pilot=dict(state="paused", events=[], council=False))]
    prof.failure = "network interrupted"
    prof.reload()
    p.get_by_role("button", name="Resume research", exact=True).click()
    expect(p.locator(".pilot-history").first).to_contain_text("1 interrupted · 1 waiting")
    assert sent() == [prof.audit, sources["id"], independent["id"], prof.audit]
    assert len(prof.calls_for("approvePlan")) == 1
    assert "interruption" in batch()["tasks"][0] and not batch()["tasks"][1].get("answer")
    assert batch()["pilot"]["state"] == "paused" and "activeTaskId" not in batch()["pilot"]
    assert sources["id"] in prof.calls_for("localTask")[2]["prompt"]
    # An interruption recorded immediately before a crash doesn't create a third attempt.
    batch()["pilot"]["state"] = "running"
    prof.reload()
    expect(p.locator(".local-strip")).to_contain_text("Paused")
    assert len(sent()) == 4 and len(prof.calls_for("approvePlan")) == 1
    prof.failure = None
    p.get_by_role("button", name="Resume research", exact=True).click()
    expect(p.locator(".pilot-history").first).to_contain_text("Complete")
    assert sent()[4:] == [prof.audit, report["id"]]
    assert prof.calls_for("approvePlan")[-1]["remaining"] == sent()[4:]
    assert prof.calls_for("approvePlan")[-1]["minutes"] == 2
    assert "interruption" not in batch()["tasks"][0]
    assert prof.audit in prof.calls_for("localTask")[-1]["prompt"]
    assert all(PRIVATE not in r["prompt"] for r in prof.calls_for("localTask"))
    # Scope errors stop the whole grant, even if another task could run.
    batch()["tasks"] = [audit, sources]
    batch()["pilot"]["state"] = "paused"
    prof.failure = "Permission denied after network timeout"
    prof.reload()
    p.get_by_role("button", name="Resume research", exact=True).click()
    expect(p.locator(".pilot-history").first).to_contain_text("Permission denied")
    assert sent()[6:] == [prof.audit] and not prof.calls_for("delegations")
    # A paused plan can resume a ready branch while a disputed input stays held.
    prof.failure = None
    held = dict(audit, answer="Private disputed answer", review=dict(action="human", reason="Review needed"))
    batch()["tasks"] = [held, report, sources]
    batch()["pilot"]["state"] = "review"
    prof.reload()
    p.click(".local-strip")
    p.get_by_role("button", name="Resume independent work", exact=True).click()
    expect(p.locator(".local-result").last).to_contain_text(sources["id"])
    assert sent()[7:] == [sources["id"]]
    assert "Private disputed answer" not in prof.calls_for("localTask")[-1]["prompt"]
    assert not batch()["tasks"][1].get("answer")
    expect(p.get_by_role("button", name="Resume independent work", exact=True)).to_have_count(0)
    assert not prof.errors, prof.errors
    prof.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        local = Path(folder) / "offline"
        shutil.copytree(ROOT / "desktop/offline", local)
        shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
        for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
            shutil.copyfile(ROOT / "static" / name, local / name)
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, (local / "index.html").as_uri(), Path(folder) / "continuity.db")
        finally:
            browser.close()
    print("M44 · independent RSI branches, retry exhaustion, restart, reapproval and permission boundary passed.")
