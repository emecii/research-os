import tempfile, threading
from server import make_server
from lab_access import issue
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
    db = d + "/lab.db"
    with make_server(0, db, True) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        lead = issue(db, "alpha", "Jane", "lead", 1)
        researcher = issue(db, "alpha", "Mark", "researcher", 1)
        worker = issue(db, "alpha", "CPU", "worker", 1)
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1400, "height": 930})
        pg.set_default_timeout(10000)
        errors = []
        pg.on("pageerror", errors.append)
        pg.on("dialog", lambda d: d.accept())
        base = "http://127.0.0.1:" + str(srv.server_port) + "/?view=store"
        pg.goto(base)

        def login(token):
            pg.fill("#token", token)
            pg.click("#login button")
            pg.wait_for_selector(".hs-card")

        def press(label):
            pg.get_by_role("button", name=label, exact=True).first.click()

        def close():
            pg.keyboard.press("Escape")

        login(researcher)
        pg.locator(".hs-open").first.click()
        press("Make a copy")
        pg.fill(".hs-publisher [name=title]", "Timing review")
        press("Submit for review")
        press("Evaluate")
        pg.wait_for_selector('.hs-success:has-text("Evaluation saved")')
        assert pg.get_by_role("button", name="Approve", exact=True).count() == 0
        close()
        pg.click("#logout")
        login(lead)
        press("Review version")
        press("Approve")
        press("Install v1.0.0")
        press("New version")
        press("Submit for review")
        press("Evaluate")
        press("Approve")
        press("Update to v1.0.1")
        pg.locator(".hs-dialog[open] select").select_option(index=1)
        press("Roll back to v1.0.0")
        pg.locator(".hs-dialog[open]").get_by_role("button", name="Use harness", exact=True).click()
        pg.wait_for_selector("#objective-dialog[open]")
        assert (
            "timing review · v1.0.0"
            in pg.locator("#attached-source").inner_text().lower()
        )
        pg.fill(
            "#objective-form [name=context]",
            "Baseline: 12, 13, 14\nCandidate: 13, 14, 15",
        )
        pg.click("#objective-form .primary")
        pg.wait_for_selector("#objective-detail")
        pg.goto(base + "&harness=4")
        pg.wait_for_selector(".hs-dialog[open]")
        press("Revoke")
        pg.wait_for_selector('.hs-warn:has-text("revoked")')
        close()
        pg.click("#logout")
        login(worker)
        assert not pg.is_visible('button:has-text("Publish harness")')
        pg.locator(".hs-open").first.click()
        assert not pg.is_visible('button:has-text("Make a copy")')
        assert not errors, errors
        print(
            "Store multi-user lifecycle, launch, rollback, revoke, deep links and worker restrictions passed."
        )
        b.close()
        srv.shutdown()
