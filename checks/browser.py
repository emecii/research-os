import tempfile
import threading
from server import make_server
from lab_access import issue
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
    db = d + "/lab.db"
    with make_server(0, db, True) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        lead = issue(db, "biology", "Jane", "lead", 1)
        worker = issue(db, "biology", "CPU", "worker", 1)
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.set_default_timeout(10000)
        errors = []
        pg.on("pageerror", errors.append)
        pg.goto("http://127.0.0.1:" + str(srv.server_port) + "/")
        pg.fill("#token", lead)
        pg.click("#login button")
        pg.click("#sample")
        pg.click('.tabs button:has-text("Evidence")')
        pg.locator("input[type=file]").set_input_files(
            dict(name="result.txt", mimeType="text/plain", buffer=b"123")
        )
        pg.click('button:has-text("Upload evidence")')
        with pg.expect_download() as dl:
            pg.click('[aria-label="Download result.txt"]')
        assert dl.value.path().read_bytes() == b"123"
        pg.click('.tabs button:has-text("Activity")')
        pg.fill("#comment textarea", "Is variance stable?")
        pg.click("#comment button")
        pg.wait_for_selector('.event:has-text("Is variance stable?")')
        pg.click('.tabs button:has-text("Overview")')
        pg.fill("#review textarea", "Looks good")
        pg.click("#review button.primary")
        pg.wait_for_selector("#detail .accepted")
        pg.click("#sample")
        pg.click('button:has-text("Cancel task")')
        pg.fill("#cancel-form textarea", "Duplicate")
        pg.click("#cancel-form .danger")
        pg.wait_for_selector("#detail .cancelled")
        pg.click("#create")
        pg.select_option("#recipe", "compare")
        pg.fill("[name=title]", "Synthetic comparison")
        pg.fill("[name=baseline]", "4 5 6")
        pg.fill("[name=candidate]", "1,2,20")
        pg.click("#new-task .primary")
        pg.wait_for_selector(".comparison footer")
        pg.set_viewport_size({"width": 375, "height": 812})
        assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
        pg.set_viewport_size({"width": 1280, "height": 900})
        pg.click("#logout")
        pg.fill("#token", worker)
        pg.click("#login button")
        pg.wait_for_selector(".task")
        assert not pg.is_visible("#create") and not pg.is_visible("#sample")
        pg.click('.tabs button:has-text("Activity")')
        assert not pg.is_visible("#comment")
        print(
            "Shared lab login, demo, upload, download, comment, acceptance, cancellation, signout, worker role passed."
        )
        assert not errors, errors
        b.close()
        srv.shutdown()
