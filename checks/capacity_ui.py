"""Two contributors opt in. A professor deliberately chooses each recommended member."""

import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server, tasks


def check(db, origin, browser):
    keys = {
        name: issue(db, "lab", name, role)
        for name, role in [("Professor", "lead"), ("Alice", "researcher"), ("Ben", "researcher")]
    }

    def call(path, data=None):
        return tasks(db, "/api/" + path, data, "Bearer " + keys["Professor"], True)

    def open_board(name):
        page = browser.new_page(viewport={"width": 375, "height": 860})
        page.set_default_timeout(5000)
        page.goto(origin + "/?view=sessions")
        page.fill("#token", keys[name])
        page.click("#login button")
        return page

    for name, skill in (("Alice", "Statistics"), ("Ben", "Python")):
        page = open_board(name)
        page.get_by_role("button", name="My availability").click()
        box = page.locator(".cap-dialog")
        expect(box.locator("[name=enabled]")).not_to_be_checked()
        box.locator("[name=enabled]").check()
        box.locator("[value=claude]").check()
        box.locator("[name=skills]").fill(skill)
        box.locator("[name=memory_mib]").fill("2048")
        assert box.evaluate("d => d.scrollWidth <= d.clientWidth")
        box.get_by_role("button", name="Save availability").click()
        expect(box).to_have_count(0)
        page.close()

    session = call("sessions", dict(title="Study", harness="codex", model="demo",
                                    prompt="1. Python analysis\n2. Statistics check"))
    call(f"sessions/{session['id']}/stop", {})
    page = open_board("Professor")
    page.locator(".rs-user .rs-delegate").click()
    dialog = page.locator(".rs-delegation[open]")
    dialog.locator(".rs-candidates label").nth(0).click()
    dialog.locator(".rs-candidates label").nth(1).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    cards = dialog.locator(".rs-task-card")
    expect(cards).to_have_count(2)
    expect(cards.first.locator("[name=assignee_id]")).to_have_value("")
    expect(cards.first.locator(".cap-choice").first).to_contain_text("Ben")
    expect(cards.last.locator(".cap-choice").first).to_contain_text("Alice")
    cards.first.get_by_text("Filter suggestions").click()
    filters = cards.first.locator(".cap-filters")
    filters.locator("select").select_option("gpu")
    expect(cards.first.locator(".cap-choice")).to_have_count(0)
    filters.locator("select").select_option("claude")
    filters.get_by_label("Minimum RAM in MiB").fill("4096")
    expect(cards.first.locator(".cap-choice")).to_have_count(0)
    filters.get_by_label("Minimum RAM in MiB").fill("1024")
    expect(cards.first.locator(".cap-choice")).to_have_count(2)
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
    cards.first.locator(".cap-choice button").first.click()
    expect(cards.last.locator(".cap-choice")).to_have_count(1)
    cards.last.locator(".cap-choice button").first.click()
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
    assert page.evaluate("capacity.rank({memory_mib:8192})") == []
    assert call("sessions")["handoffs"] == []
    dialog.get_by_text("Publish 2 tasks", exact=True).click()
    expect(dialog).to_have_count(0)
    assert all(p["available"] == 0 for p in call("capacity")["contributors"])
    page.close()
    print("Opt-in, mobile availability, matching, draft load and explicit assignment passed.")


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    path = tmp + "/capacity.db"
    with make_server(0, path, True) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        chrome = pw.chromium.launch(channel="chrome")
        try:
            check(path, f"http://127.0.0.1:{server.server_port}", chrome)
        finally:
            chrome.close()
            server.shutdown()
