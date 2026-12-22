"""Exercise workspace navigation on narrow screens and across breakpoints."""

import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from lab_access import issue
from server import make_server

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    db = folder + "/test.db"
    with make_server(0, db, True) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 494, "height": 850})
        page.set_default_timeout(4000)
        page.goto(f"http://127.0.0.1:{srv.server_port}")
        page.fill("#token", issue(db, "pilot", "Owner", "lead"))
        page.click("#login button")
        page.wait_for_selector("#page-title")
        toggle = page.locator("#workspace-switch")
        nav = page.locator("#views")
        for width in [494, 320, 375, 390, 600, 760, 761, 850, 1024, 1090, 1091, 1440]:
            page.set_viewport_size({"width": width, "height": 850})
            if toggle.is_visible():
                toggle.click()
            expect(nav).to_be_visible()
            expect(nav.locator("button")).to_have_count(9)
            assert nav.evaluate(
                """n=>n.scrollWidth <= n.clientWidth && [...n.children].every(b=>b.scrollWidth<=b.clientWidth+1 && b.getBoundingClientRect().right<=innerWidth)"""
            ), width
            assert page.locator("aside").evaluate(
                "e=>e.scrollWidth <= e.clientWidth"
            ), width
            if width <= 760:
                expect(toggle).to_be_visible()
                page.keyboard.press("Escape")
                expect(nav).to_be_hidden()
                expect(toggle).to_be_focused()
        page.set_viewport_size({"width": 375, "height": 812})
        for i in range(9):
            toggle.click()
            button = nav.locator("button").nth(i)
            label = button.inner_text()
            button.click()
            expect(nav).to_be_hidden()
            expect(toggle).to_contain_text(label)
            expect(page.locator("#page-title")).to_have_text(label)
        browser.close()
        srv.shutdown()
        print("All 9 views and 12 viewport widths passed.")
