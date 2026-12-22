"""Delegate excerpts from two turns without sharing the original private conversation."""

import tempfile
import threading
from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server, tasks


def check(db, origin, browser):
    keys = [issue(db, "example", name, role) for name, role in
            [("Professor", "lead"), ("Alex", "researcher"), ("Jo", "researcher")]]

    def call(path="sessions", data=None, key=keys[0]):
        return tasks(db, "/api/" + path, data, "Bearer " + key, True)

    session = call("sessions", dict(title="Study", harness="codex", model="demo",
                                prompt="Check the control. Private budget note."))
    path = "sessions/" + str(session["id"]) + "/"
    runner = call(path + "key", {})["token"]
    job = call(path + "poll", {}, runner)["job"]
    plan = """## Next steps
1. **Survey papers** — find three papers.
   - Deliverable: Annotated bibliography
2. Compare methods and report sources.
3. Private budget note."""
    call(path + "finish", dict(lease=job["lease"], text=plan, done=True), runner)
    page = browser.new_page(viewport={"width": 375, "height": 860})
    page.set_default_timeout(5000)
    page.goto(origin + "/?view=sessions")
    page.fill("#token", keys[0])
    page.click("#login button")
    page.locator(".rs-user .research-text p").evaluate("""p => {
        const r = document.createRange();
        r.setStart(p.firstChild, 0);
        r.setEnd(p.firstChild, 18);
        const s = window.getSelection();
        s.removeAllRanges();
        s.addRange(r);
    }""")
    page.locator(".rs-user .rs-delegate").click()
    dialog = page.locator(".rs-delegation[open]")
    expect(dialog.locator(".rs-candidates input:checked")).to_have_count(1)
    dialog.locator("[name=source]").select_option("2")
    dialog.locator(".rs-candidates label").first.click()
    dialog.get_by_text("Review tasks", exact=True).click()
    cards = dialog.locator(".rs-task-card")
    expect(cards).to_have_count(2)
    expect(cards.first.locator("[name=brief]")).to_have_value("Check the control.")
    expect(cards.last.locator("[name=title]")).to_have_value("Survey papers")
    expect(cards.last.locator("[name=criteria]")).to_have_value("Annotated bibliography")
    members = {m["name"]: str(m["id"]) for m in call()["members"]}
    for card, name in ((cards.first, "Alex"), (cards.last, "Jo")):
        card.locator("[name=assignee_id]").select_option(members[name])
    cards.first.locator("[name=criteria]").fill("Confirm settings")
    dialog.get_by_text("Back", exact=True).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    cards.last.get_by_text("Add context from another message").click()
    cards.last.locator("[name=context]").select_option("1")
    expect(cards.last.locator("[name=excerpt]")).to_have_value("Check the control. Private budget note.")
    cards.last.locator("[name=excerpt]").fill("Check the control.")
    cards.last.get_by_text("Append to brief").click()
    cards.first.get_by_text("Preview research.md").click()
    preview = cards.first.locator("pre").text_content()
    assert "Confirm settings" in preview
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
    dialog.get_by_text("Publish 2 tasks", exact=True).click()
    expect(page.locator(".rs-side")).to_contain_text("Delegated · 2")
    for i in (1, 2):
        share, = call(key=keys[i])["handoffs"]
        branch = call(f"handoffs/{share['id']}/continue",
                      dict(harness="claude", model="sonnet"), keys[i])
        brief, = branch["files"]
        assert "Private" not in brief["content"] and "Compare methods" not in brief["content"]
        if i == 1:
            assert brief["content"] == preview
        else:
            assert "Survey papers" in brief["content"] and "Check the control." in brief["content"]
    print("Selected passage, two sources, recipient previews and two isolated branches passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        db = tmp + "/test.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                check(db, f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
