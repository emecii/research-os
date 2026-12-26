"""Follow-up preparation, routing and approved prompt in a disposable Studio."""
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from roundtrip_ui import Client, PRIVATE, ROOT, STAMP, issue


def exercise(browser, folder):
    offline = folder / "offline"
    shutil.copytree(ROOT / "desktop/offline", offline)
    shutil.copyfile(ROOT / "desktop/continuation.js", offline / "continuation.js")
    for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
        shutil.copyfile(ROOT / "static" / name, offline / name)
    db = folder / "memory.db"
    c = Client(browser, (offline / "index.html").as_uri(), db, issue(db, "memory", "Lead", "lead"), professor=True)
    s = c.vault["state"]["sessions"][0]
    s["decisions"] = [dict(text="Approve K vs K+V only", source="Studio", at=STAMP)]
    s["localRuns"] = []
    for title, answer, agent in [
        ("Next check", "Earlier audit unavailable. Test on held-out data.", "codex"),
        ("Audit", "Five development states, two incidents. Both arms repaired 0/5.", "codex"),
        ("Other", PRIVATE, "claude"),
    ]:
        t = dict(id=str(uuid4()), provider=agent, title=title, description="Development only.",
                 answer=answer, dependsOn=[], criteria=["Show counts."], budget=2)
        s["localRuns"].append(dict(tasks=[t], context=PRIVATE))
    c.reload()
    p = c.page
    def draft():
        p.locator(".research-session").get_by_role("button", name="Plan next tasks").click()
        expect(p.get_by_label("Include shared context")).to_be_checked()
        context = p.get_by_label("Shared context", exact=True).input_value()
        assert all(x in context for x in ("0/5", "Earlier audit unavailable", "K vs K+V only", "Development only."))
        assert PRIVATE not in context
        assert "No held-out data" in p.locator(".task-card").get_by_label("Brief").input_value()
    draft()
    p.get_by_role("button", name="Plan with Codex").click()
    expect(p.locator(".plan-note")).to_contain_text("Review the suggested")
    assert "0/5" not in c.calls_for("planTasks")[0]["prompt"]
    p.get_by_label("Agent", exact=True).select_option("claude")
    expect(p.get_by_label("Include shared context")).to_be_disabled()
    expect(p.get_by_label("Include shared context")).not_to_be_checked()
    p.locator(".destination select").select_option("member")
    expect(p.get_by_label("Include shared context")).to_be_disabled()
    assert not c.calls_for("delegations") and not c.calls_for("approvePlan")
    p.click("#close")
    c.reload()
    draft()
    c.control("Start Autopilot")
    expect(p.locator(".research-session")).to_contain_text("1 of 1 answered")
    prompt = c.calls_for("localTask")[0]["prompt"]
    assert "0/5" in prompt and PRIVATE not in prompt and "No held-out data" in prompt
    assert not c.errors, c.errors
    c.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, Path(folder))
        finally:
            browser.close()
    print("Reopened project memory, private planner, changed destinations and approved local input passed.")
