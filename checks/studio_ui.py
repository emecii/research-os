"""Exercise native Studio with synthetic discovery and real shared-session APIs."""

from pathlib import Path
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from server import make_server, tasks


def exercise(page, db, origin):
    lead = issue(db, "studio", "Professor", "lead")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(6000)
    page.add_init_script("""
      window.discovery = {python:true, codex:false, claude:true, docker:false, sessions:[]};
      window.actions = [];
      window.webkit = {messageHandlers:{researchOS:{postMessage:async ({action})=>{
        window.actions.push(action);
        if (action === 'status') return window.discovery;
        throw Error('No agent launches in this test');
      }}}};
    """)
    page.goto(origin + "/?view=sessions")
    page.fill("#token", lead)
    page.click("#login button")
    expect(page.locator(".studio-tools")).to_contain_text("Claude Code")
    expect(page.locator(".studio-access")).to_contain_text("administrators")
    expect(page.locator(".studio-access")).to_contain_text("do not sync")
    assert set(page.evaluate("window.actions")) == {"status"}
    for width in (375, 840, 1350):
        page.set_viewport_size({"width": width, "height": 880})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def press(name):
        page.get_by_role("button", name=name, exact=True).click()

    def call(route, payload=None, token=lead):
        return tasks(db, "/api/" + route, payload, "Bearer " + token, True)

    press("New research")
    modal = page.locator(".rs-dialog[open]")
    expect(modal.locator("[name=harness]")).to_have_value("claude")
    expect(modal.locator(".studio-note")).to_contain_text("Claude Code")
    modal.locator("[name=title]").fill("Synthetic test")
    modal.locator("[name=prompt]").fill("Review this evidence")
    modal.get_by_label("Start on this Mac").uncheck()
    press("Start research")
    expect(page.locator(".rs-thread")).to_contain_text("Review this evidence")
    assert "start" not in page.evaluate("window.actions")
    sid = call("sessions")["sessions"][0]["id"]
    prefix = f"sessions/{sid}/"
    key = call(prefix + "key", {})["token"]
    job = call(prefix + "poll", {}, key)["job"]
    call(prefix + "pulse", {"lease": job["lease"], "partial": "Work in progress"}, key)
    page.evaluate("refresh(true)")
    expect(page.locator(".rs-agent")).to_contain_text("Work in progress")
    expect(page.locator(".studio-save")).to_have_count(0)
    call(prefix + "finish", dict(lease=job["lease"], text="Checked result", files=[], done=True), key)
    page.evaluate("refresh(true)")
    press("Save to dashboard")
    expect(page.locator(".studio-save")).to_have_text("Remove from dashboard")
    assert call("sessions")["sessions"][0]["dashboard_messages"] == [2]
    page.reload()
    press("Remove from dashboard")
    expect(page.locator(".studio-save")).to_have_text("Save to dashboard")
    assert call("sessions")["sessions"][0]["dashboard_messages"] == []
    press("Studio settings")
    page.evaluate("window.discovery = {python:false,claude:true,codex:true}")
    press("Check again")
    expect(modal).to_contain_text("Install Python 3.11")
    press("Close")
    page.evaluate("""() => { window.chooseSessionLog = (_, next) => next({
        provider:"codex",messages:[{role:"assistant",text:"<em>Selected text</em>"}]
    }); }""")
    page.locator('[data-rs-action="bring"]').click()
    modal.locator(".studio-selection summary").click()
    expect(modal.locator(".studio-selection pre")).to_have_text("<em>Selected text</em>")
    expect(modal.locator(".studio-selection em")).to_have_count(0)
    modal.locator("[name=harness]").select_option("claude")
    expect(modal.locator(".studio-note")).to_contain_text("Claude Code")
    modal.get_by_role("button", name="Import session", exact=True).click()
    expect(page.locator(".rs-thread")).to_contain_text("Selected text")
    expect(page.locator(".studio-save")).to_have_count(0)
    assert "start" not in page.evaluate("window.actions")
    assert not errors, errors


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        db = Path(folder) / "studio.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                exercise(browser.new_page(), db, f"http://127.0.0.1:{srv.server_port}")
            finally:
                browser.close()
                srv.shutdown()
    print("Native discovery, storage guidance, selective import and dashboard selection passed.")
