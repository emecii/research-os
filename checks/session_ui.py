"""Two users in separate Chrome contexts. Feed synthetic replies through the runner API."""

import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from lab_access import issue
from server import make_server, tasks


def exercise(db, origin, browser):
    owner = issue(db, "pilot", "Professor", "lead")
    peer = issue(db, "pilot", "Student", "researcher")
    errors = []

    def call(user, path="sessions", data=None):
        return tasks(
            db, "/api/" + path, data, authorization="Bearer " + user, shared=True
        )

    def open_page(user, width):
        pg = browser.new_page(viewport={"width": width, "height": 880})
        pg.set_default_timeout(9000)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(origin + "/?view=sessions")
        pg.fill("#token", user)
        pg.click("#login button")
        pg.wait_for_selector(".rs-workspace")
        return pg

    def press(pg, label):
        pg.get_by_role("button", name=label, exact=True).first.click()

    def fill(pg, field, value):
        pg.fill(f".rs-dialog[open] [name={field}]", value)

    def complete(pg, user, harness, text):
        s = call(user)["sessions"][0]
        path = f"sessions/{s['id']}/"
        key = call(user, path + "key", {})["token"]
        job = call(key, path + "poll", {})["job"]
        assert job["harness"] == harness
        call(
            key,
            path + "pulse",
            dict(lease=job["lease"], partial="Checking the statement"),
        )
        pg.evaluate("refresh(true)")
        expect(pg.locator(".rs-thread")).to_contain_text("Checking the statement")
        call(key, path + "finish", dict(lease=job["lease"], text=text, done=True))
        call(user, path + "disconnect", {})
        pg.evaluate("refresh(true)")
        expect(pg.locator(".rs-thread")).to_contain_text(text)
        return str(job["prompt"])

    a = open_page(owner, 1320)
    press(a, "New research")
    fill(a, "title", "Odd numbers")
    fill(a, "prompt", "Check N=4. Private working note.")
    press(a, "Start research")
    a.wait_for_selector(".rs-thread")
    complete(a, owner, "codex", "Four odd numbers make a square of side four.")
    for name, body in [
        ("private.md", "Private lab input"),
        ("layers.txt", "One, three, five, seven"),
    ]:
        press(a, "Add file")
        fill(a, "name", name)
        fill(a, "content", body)
        press(a, "Save file")
        expect(a.locator(".rs-side")).to_contain_text(name)
    a.fill(".rs-compose textarea", "Draft stays in the parent")
    a.evaluate("refresh(true)")
    expect(a.locator(".rs-compose textarea")).to_have_value("Draft stays in the parent")
    press(a, "Delegate")
    fill(a, "title", "Generalize the proof")
    fill(a, "criteria", "State the induction invariant")
    assert not a.locator(".rs-dialog [type=checkbox]:checked").count()
    a.locator(".rs-dialog [name=message_ids]").last.check()
    a.locator('.rs-dialog [name=files][value="layers.txt"]').check()
    press(a, "Generate brief")
    md = a.input_value(".rs-dialog[open] [name=markdown]")
    assert "Private" not in md and "Four odd numbers" in md
    fill(a, "markdown", md + "\nUse induction.")
    member = next(m for m in call(owner)["members"] if m["name"] == "Student")
    a.select_option(".rs-dialog[open] [name=assignee_id]", str(member["id"]))
    press(a, "Publish task")
    expect(a.locator(".rs-side")).to_contain_text("Delegated")
    b = open_page(peer, 375)
    press(b, "Shared with me")
    press(b, "Continue research")
    fill(b, "prompt", "Prove the statement for all N.")
    press(b, "Start branch")
    expect(b.locator(".rs-side")).to_contain_text("layers.txt")
    assert "private.md" not in b.inner_text(".rs-side")
    context = complete(b, peer, "claude", "Layer n adds the next odd number.")
    assert all(
        part in context
        for part in ["Use induction.", "One, three, five, seven", "Four odd numbers"]
    )
    assert "Private lab input" not in context and "Private working note" not in context
    assert b.evaluate("document.documentElement.scrollWidth<=innerWidth")
    press(b, "Submit contribution")
    fill(b, "summary", "Layer n adds 2n-1 cells.")
    b.locator('.rs-dialog [name=files][value="layers.txt"]').check()
    press(b, "Submit for review")
    expect(b.locator(".rs-side")).to_contain_text("In review")
    a.reload()
    press(a, "Review contribution")
    fill(a, "note", "The invariant checks out.")
    press(a, "Accept contribution")
    expect(a.locator(".rs-thread")).to_contain_text("Accepted contribution")
    expect(a.locator(".rs-side")).to_contain_text("contribution-1-layers.txt")
    b.reload()
    expect(b.locator(".rs-side")).to_contain_text("Accepted")
    assert not errors, errors
    print(
        "Session streaming, selective handoff, cross-provider branch, review and incorporation passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        db = tmp + "/sessions.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel="chrome")
            try:
                exercise(db, f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
