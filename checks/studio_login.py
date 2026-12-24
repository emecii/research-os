"""The Mac callback removes codes from history and forwards only a single valid UUID."""
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1] / "static"
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.route("https://research.test/**", lambda r: r.fulfill(path=root / r.request.url.split("?")[0].split("/")[-1]))
    url = "https://research.test/studio-login.html"
    for query in ("?code=bad", "?error=denied", "#access_token=test"):
        page.goto("about:blank")
        page.goto(url + query)
        expect(page.locator("#return")).to_be_hidden()
        assert page.url == url
    code = str(uuid4())
    page.goto(url + "?code=" + code)
    assert page.url == url
    expect(page.locator("#open")).to_have_attribute("href", "researchos-studio://signin?code=" + code)
    assert page.locator("#code").input_value() == code
    assert page.evaluate('JSON.stringify([sessionStorage,localStorage])') == '[{},{}]'
    browser.close()
print("Mac login callback and URL cleanup passed.")
