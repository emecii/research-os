"""Exercise one planning turn, explicit review, and dispatch on an isolated lab."""
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from server import make_server, tasks


def check(db, origin, browser):
    key = issue(db, "example", "Professor", "lead")
    issue(db, "example", "Collaborator", "researcher")

    def call(path, data=None, token=key):
        return tasks(db, "/api/" + path, data, "Bearer " + token, True)

    session = call("sessions", dict(title="RSI literature survey", harness="codex", model="demo"))
    path = "sessions/" + str(session["id"]) + "/"
    runner = call(path + "key", {})["token"]
    call(path + "poll", {}, runner)
    page = browser.new_page(viewport={"width": 390, "height": 860})
    page.set_default_timeout(5000)
    page.goto(origin + "/?view=sessions")
    page.fill("#token", key)
    page.click("#login button")
    plan = page.get_by_role("button", name="Plan research", exact=True)
    plan.click()
    page.locator("[name=task_count]").select_option("3")
    page.get_by_text("Generate plan", exact=True).click()
    expect(page.locator("dialog[open]")).to_have_count(0)
    job = call(path + "poll", {}, runner)["job"]
    assert "RSI literature survey" in str(job) and "exactly 3 executable tasks" in str(job)
    answer = """**Objective:** Evaluate recursive self-improvement.

## Task 1 — Collect preprints
**Depends on:** none

Find two papers.
**Success criteria:** Cite both preprints.

## Task 2 — Verify conference records
**Depends on:** none

Consult public proceedings.
**Success criteria:** Cite a reviewed paper.

## Task 3 — Compare evidence
**Depends on:** 1, 2

Combine the results.
**Success criteria:** Document any disagreements."""
    call(path + "finish", dict(lease=job["lease"], text=answer, done=True), runner)
    page.evaluate("refresh(true)")
    plan.click()
    page.get_by_text("Review existing plan", exact=True).click()
    dialog = page.locator(".rs-delegation[open]")
    expect(dialog.locator(".rs-order")).to_contain_text("2 ready now · 1 waiting")
    expect(dialog.locator("[name=criteria]").last).to_have_value("Document any disagreements.")
    assert "Depends on" not in dialog.locator("[name=brief]").last.input_value()
    for select in dialog.locator("[name=assignee_id]").all():
        select.select_option("project")
    dialog.get_by_text("Back", exact=True).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    expect(dialog.locator(".rs-order")).to_contain_text("2 ready now · 1 waiting")
    with page.expect_response("**/api/handoffs/delegate") as response:
        dialog.get_by_text("Publish 3 tasks", exact=True).click()
    assert response.value.ok
    payload = response.value.request.post_data_json
    assert payload["tasks"][2]["depends_on"] == [1, 2]
    assert page.evaluate("p => !!readPlanDependencies(p).warning",
                         ["Task 1\nDepends on: 2", "Task 2\nDepends on: 1"])
    assert page.evaluate("p => readPlanDependencies(p)", ["Task 1\n\n~~~\nDepends on: 2\n~~~"]) is None
    page.close()
    print("Plan request, reviewed dependencies, parallel dispatch and invalid plan handling passed.")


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
