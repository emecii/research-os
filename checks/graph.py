"""Exercise graph, restart persistence and context handoff in a temporary lab."""

from contextlib import contextmanager
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright
from server import make_server, tasks
from lab_access import issue


@contextmanager
def running(path):
    with make_server(0, path, shared=True) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}/?view=graph"
        finally:
            srv.shutdown()
            thread.join()


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
    path = Path(tmp) / "lab.db"
    token = issue(path, "alpha", "Professor", "lead")

    def api(route, body=None):
        return tasks(
            path, "/api/" + route, body, authorization="Bearer " + token, shared=True
        )

    pin = api("harnesses")[0]
    api(f"harnesses/{pin['id']}/install", {})
    api("objectives", dict(harness_id=pin["id"], harness_digest=pin["digest"]))
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1360, "height": 940})
    errors = []
    page.on("pageerror", errors.append)
    page.set_default_timeout(7000)

    def login(url):
        page.goto(url)
        if page.locator("#token").is_visible() or not page.evaluate(
            'sessionStorage.getItem("research-os-token")'
        ):
            page.fill("#token", token)
            page.click("#login button")
        page.wait_for_selector(".kg-detail")

    with running(path) as url:
        login(url)
        page.locator(".kg-node").first.click()
        page.wait_for_selector('.kg-detail a:has-text("View harness")')
        page.get_by_role("button", name="Add claim").click()
        page.fill(".kg-modal [name=title]", "Compare independent samples")
        page.fill(
            ".kg-modal [name=body]", "This experiment needs an additional control."
        )
        page.click(".kg-modal .primary")
        page.wait_for_selector('.kg-detail h2:has-text("Compare independent")')
        page.get_by_role("button", name="Link evidence").click()
        page.select_option(".kg-modal [name=target]", "objective:1")
        page.select_option(".kg-modal [name=kind]", "contradicts")
        page.fill(".kg-modal textarea", "The cohort definition differs.")
        page.click(".kg-modal .primary")
        page.wait_for_selector(".kg-conflict")
        before = api("knowledge")
        claim = next(n for n in before["nodes"] if n["kind"] == "claim")
        assert len(before["nodes"]) == 3 and len(before["edges"]) == 2
    with running(path) as url:
        login(url + "&node=" + claim["id"])
        assert before == api("knowledge")
        assert api("harnesses")[0]["installed"]
        page.click('.kg-detail button:has-text("Use in objective")')
        page.fill(
            "#objective-form [name=objective]", "Which independent controls are needed?"
        )
        page.fill("#objective-form [name=model]", "research-agent")
        page.click("#objective-form .primary")
        page.wait_for_selector("#objective-detail")
        assert api("objectives")[0]["knowledge_sources"][0]["body"] == claim["body"]
        page.goto(url + "&node=" + claim["id"])
        page.click('.kg-conflict button:has-text("Retract")')
        page.fill(".kg-modal textarea", "Cohort discrepancy resolved.")
        page.click(".kg-modal .danger")
        page.wait_for_selector(".kg-conflict", state="detached")
        assert len(api("knowledge/retractions")["retractions"]) == 1
        page.fill(".kg-tools input", "cohort")
        page.fill(".kg-tools input", "independent")
        page.wait_for_selector(".kg-results button")
        page.set_viewport_size({"width": 375, "height": 810})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
    browser.close()
    print(
        "Graph persistence, provenance, annotations, evidence reuse and retraction passed"
    )
