"""Exercise the signed-out, offline sample without accounts or provider calls."""
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright
from server import make_server


def check(origin, browser):
    for width in (320, 390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(4000)
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin + "/?view=sessions")
        start = page.get_by_role("button", name="Try a research example")
        expect(start).to_be_visible()
        page.on("request", lambda req: requests.append(req.url))
        page.context.set_offline(True)
        start.click()
        demo = page.locator(".demo[open]")

        def press(label):
            demo.get_by_role("button", name=label, exact=True).click()

        def fits():
            assert demo.evaluate("d => d.scrollWidth <= d.clientWidth"), width

        fits()
        expect(demo.locator(".demo-stat strong").first).to_have_text("15.11 ms")
        slider = demo.get_by_role("slider")
        slider.press("End")
        expect(demo.locator(".demo-stat strong").first).to_have_text("20.44 ms")
        expect(demo.locator(".demo-stat strong").last).to_have_text("12.00 ms")
        press("Simulate handoff")
        expect(demo).to_contain_text("20.44 ms, so most requests")
        fits()
        press("Accept conclusion")
        expect(demo).to_contain_text("Look again")
        press("Challenge conclusion")
        expect(demo).to_contain_text("The median stayed at 12 ms")
        fits()
        press("Try another value")
        slider.press("Home")
        expect(demo.locator(".demo-stat strong").first).to_have_text("12.11 ms")
        press("Simulate handoff")
        press("Challenge conclusion")
        press("Finish review")
        expect(start).to_be_focused()
        start.click()
        expect(demo.locator(".demo-stat strong").first).to_have_text("15.11 ms")
        press("Back to sign in")
        expect(page.locator("#login")).to_be_visible()
        assert not errors and not requests, (errors, requests)
        page.close()
    print("Local demo passed offline at 320, 390 and 1280 px. No requests made.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with make_server(0, tmp + "/test.db", True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                check(f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
