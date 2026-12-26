"""Offline M46 regression with a fake provider and the real Studio review queue."""
import json
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from roundtrip_ui import Client, ROOT, PRIVATE, issue


class Reviewer(Client):
    def bridge(self, req):
        if req["action"] == "localTask":
            self.calls.append(req)
            return dict(provider=req["provider"], text="K+V changed 4/5 attempts. It improved repairs.\nAutopilot: READY")
        if req["action"] == "planExpert":
            self.calls.append(req)
            assert PRIVATE not in json.dumps(req) and "prompt" not in req
            if req["role"] == "evidence":
                return dict(text=json.dumps(dict(verdict="challenge", reason="Changed code is not a successful repair.")))
            return dict(text=json.dumps(dict(verdict="continue", reason="Keep this provisional.")))
        return super().bridge(req)


def exercise(browser, url, db):
    prof = Reviewer(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    p = prof.page
    first = dict(id=str(uuid4()), title="Audit the repair attempts", provider="codex", description="K and K+V both repaired 0/5.",
                 criteria=["Report both denominators."], dependsOn=[], budget=1)
    second = dict(first, id=str(uuid4()), title="Synthesize conclusions", dependsOn=[first["id"]])
    prof.vault["state"]["sessions"][0]["localRuns"] = [
        dict(context="Five development states from two incidents. Development only.", tasks=[first, second],
             pilot=dict(state="paused", events=[], council=True))]
    prof.reload()
    p.get_by_role("button", name="Resume research", exact=True).click()
    expect(p.locator(".decision-card")).to_contain_text("Changed code is not a successful repair.")
    expect(p.locator(".local-result")).to_have_count(2)
    expect(p.get_by_role("button", name="Use result", exact=True)).to_have_count(0)
    assert len(prof.calls_for("localTask")) == 1
    assert [r["role"] for r in prof.calls_for("planExpert")] == ["method", "evidence", "challenge"]
    # A crash after saving the answer cannot bypass the local grouping check.
    saved = prof.vault["state"]["sessions"][0]["localRuns"][0]
    saved["pilot"]["state"] = "running"
    saved["tasks"][0].update(answer="Five independent trials.\nAutopilot: READY", review={"action": "pending"})
    prof.reload()
    p.get_by_role("button", name="Review decision", exact=True).click()
    expect(p.locator(".decision-card")).to_contain_text("5 observations within 2 incidents")
    assert len(prof.calls_for("localTask")) == 1 and len(prof.calls_for("planExpert")) == 3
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
            exercise(browser, (local / "index.html").as_uri(), Path(folder) / "reviews.db")
        finally:
            browser.close()
    print("M46 · scientific dissent, blocked reuse and crash recovery passed.")
