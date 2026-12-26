"""Run against a built Studio bundle and a local Bank export. Provider replies are fixtures."""
import json
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from roundtrip_ui import Client, PRIVATE, ROOT, STAMP, issue


class Replay(Client):
    def bridge(self, req):
        if req["action"] == "localTask":
            self.calls.append(req)
            assert "K repaired 0/5" in req["prompt"] and PRIVATE not in req["prompt"]
            assert "No held-out data" in req["prompt"] and "ledger.json" not in req["prompt"]
            return dict(provider="codex", text="Saved receipt reports 0/5 repairs per arm. Check all five "
                        "state pairs by incident against the ledger in ten minutes. Pass if counts agree.\nAutopilot: READY")
        if req["action"] == "planExpert":
            self.calls.append(req)
            return dict(text=json.dumps(dict(verdict="continue", reason="Development counts only.")))
        return super().bridge(req)


def exercise(browser, db, pkg):
    url = (ROOT / ".runs/Research OS.app/Contents/Resources/offline/index.html").as_uri()
    c = Replay(browser, url, db, issue(db, "pilot", "Lead", "lead"), professor=True)
    p = c.page
    s = c.vault["state"]["sessions"][0]
    record = pkg.pop("record")
    assert record["replay"]
    s["experiments"] = [dict(record, snapshot=pkg)]
    s["decisions"] = [dict(text="Approve K vs K+V only", at=STAMP)]
    digest = record["result"]["input_sha256"][pkg["entrypoint"]]
    old = dict(id=str(uuid4()), title="Prior audit", provider="codex", description="Development only.",
               criteria=["Report counts."], dependsOn=[], budget=1, answer="Prior result unavailable.")
    workspace = dict(old, id=str(uuid4()), title="Implementation", workspace=dict(
        integrity=dict(valid=True), sources=[dict(sha256=digest)], changed=["example.py"]))
    s["localRuns"] = [dict(context=PRIVATE, tasks=[t]) for t in (old, workspace)]
    s["taskLinks"] = dict(a=dict(title="Check labels", ownerLabel="Analyst", status="running",
                                  progress="Two incidents checked"), b=dict(title="Update table",
                                  status="blocked", dependsOn=["a"], ownerLabel="Editor"))
    c.reload()
    p.click("#project")
    expect(p.locator(".project-board")).to_contain_text("Waiting for Check labels")
    expect(p.locator(".project-board")).to_contain_text("Analyst")
    assert not c.calls_for("delegations")
    p.click("#close")
    p.get_by_role("button", name="Plan next tasks", exact=True).click()
    expect(p.get_by_label("Include shared context")).to_be_checked()
    p.get_by_label("Expert Council", exact=True).check()
    c.control("Start Autopilot")
    expect(p.locator(".research-session")).to_contain_text("1 of 1 answered")
    assert [r["role"] for r in c.calls_for("planExpert")] == ["method","evidence","challenge"]
    c.reload()
    p.click("#project")
    p.locator(".project-history > summary").click()
    p.locator(".project-history details summary").first.click()
    expect(p.locator(".project-board")).to_contain_text("Council supports reuse")
    expect(p.locator(".project-board")).to_contain_text("0/5 repairs per arm")
    assert len(c.calls_for("localTask")) == 1 and not c.errors, c.errors
    c.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, Path(tmp)/"project.db", json.loads(Path(sys.argv[1]).read_text()))
        finally:
            browser.close()
    print("Bundled Studio passed. Saved Bank receipt, project board, follow-up, simulated execution, three reviews and reopen.")
