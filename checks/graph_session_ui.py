"""Five-task RSI dependency graph rendered from a disposable shared lab."""
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server, tasks


def check(db, origin, browser):
    lead = issue(db, "example", "Professor", "lead")
    peer = issue(db, "example", "Alex", "researcher")

    def call(path="sessions", data=None, key=lead):
        return tasks(db, "/api/" + path, data, "Bearer " + key, True)

    sid = call("sessions", dict(title="RSI research", harness="codex", model="demo",
                                prompt="Compare evidence for recursive self-improvement."))["id"]
    route = f"sessions/{sid}/"
    runner = call(route + "key", {})["token"]
    job = call(route + "poll", {}, runner)["job"]
    call(route + "finish", dict(lease=job["lease"], text="Ready to delegate.", done=True), runner)
    member = next(m["id"] for m in call()["members"] if m["name"] == "Alex")
    titles = ["arXiv papers", "Conference papers", "Industry reports", "Evaluate evidence", "Synthesis"]
    ids = call("handoffs/delegate", dict(
        session_id=sid, request_key="graph",
        tasks=[dict(title=title, brief="Check " + title, criteria="Provide citations",
                    message_id=1, assignee_id=member, depends_on=deps)
               for title, deps in zip(titles, [[], [], [], [1, 2, 3], [4]])],
    ))
    errors = []

    def login(key):
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(5000)
        page.goto(origin + "/?view=sessions")
        page.fill("#token", key)
        page.click("#login button")
        page.locator(".rs-workspace").wait_for()
        return page

    page = login(lead)
    graph = page.locator(".rs-execution")
    nodes = graph.locator(".rs-task-node")
    expect(nodes).to_have_count(5)
    expect(graph.locator(".rs-stage")).to_have_count(3)
    expect(graph.locator("path[d]")).to_have_count(4)
    expect(nodes.first).to_contain_text("Alex")
    expect(nodes.nth(3)).to_contain_text("Waiting")
    for width in (1440, 375):
        page.set_viewport_size({"width": width, "height": 910})
        page.wait_for_function("""mobile => {
            const nodes = document.querySelectorAll('.rs-task-node');
            const [a,b] = [nodes[0], nodes[3]].map(n => n.getBoundingClientRect());
            return mobile ? a.bottom < b.top && a.left === b.left : a.right < b.left;
        }""", arg=width == 375, timeout=5000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert graph.locator(".rs-map-scroll").evaluate("n => n.scrollWidth <= n.clientWidth")
        nodes.nth(3).focus()
        nodes.nth(3).press("Enter")
        expect(page.locator("dialog[open]")).to_contain_text("Evaluate evidence")
        page.keyboard.press("Escape")
    graph.locator("summary").click()
    page.evaluate("refresh(true)")
    expect(nodes.first).not_to_be_visible()
    graph.locator("summary").click()
    for i, hid in enumerate(ids[:3]):
        route = f"handoffs/{hid}/"
        branch = call(route + "continue", dict(harness="claude", model="sonnet"), peer)
        page.evaluate("refresh(true)")
        expect(nodes.nth(i)).to_contain_text("Taken")
        call(route + "submit", dict(session_id=branch["id"], summary="Results"), peer)
        page.evaluate("refresh(true)")
        expect(nodes.nth(i)).to_contain_text("For review")
        nodes.nth(i).click()
        dialog = page.locator("dialog[open]")
        dialog.get_by_role("button", name="Review contribution").click()
        dialog.locator("[name=shared_summary]").fill("Checked")
        dialog.get_by_role("button", name="Accept contribution").click()
        expect(nodes.nth(i)).to_contain_text("Accepted")
        expect(nodes.nth(3)).to_contain_text("Waiting" if i < 2 else "Not taken")
    expect(graph.locator("summary")).to_contain_text("3 of 5 accepted")
    expect(graph.locator("path.accepted")).to_have_count(3)
    expect(nodes.last).to_contain_text("Waiting")
    recipient = login(peer)
    expect(recipient.locator(".rs-execution")).to_have_count(0)
    assert not errors, errors
    print("Desktop and mobile graph, keyboard inspection, review, live unlock and session isolation passed.")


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
