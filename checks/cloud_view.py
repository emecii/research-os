"""Exercise the read-only cloud projection in Chrome without any backend calls."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


STATIC = Path(__file__).resolve().parents[1] / "static"
DAY = "2026-06-01T12:00:00Z"
REPORT = "## Results\n\n**Two** gains on 12 probes.\n\n<img src=x onerror=alert(1)>"
DATA = dict(project="lab", name="Professor", studies=[
    dict(id=1, title="Can a minimal execution check improve the next repair?",
         total=3, accepted=3, review=0, active=0, updated_at=DAY,
         findings=[dict(id=3, task_id=2, title="Paired repair outcomes", accepted_at=DAY,
                        summary="Six became eight. **Boundary** cases only.", author="Alex")],
         reports=[dict(id="1-7", title="Final synthesis · Plan #2", text=REPORT,
                       created_at=DAY, sources=[dict(task_id=2, contribution_id=3)])]),
    dict(id=2, title="Measuring repair costs", total=3, accepted=1, review=2, active=0,
         updated_at=None, reports=[], findings=[]),
    dict(id=3, title="Research notes", total=0, accepted=0, review=0, active=0,
         updated_at=None, reports=[dict(id="3-1", title="Saved result · Research notes",
                                       text="A saved answer.", created_at=None, sources=[])],
         findings=[]),
])


def check(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 850})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: errors.append(req.url))
    page.set_default_timeout(3500)
    page.set_content('<div id="host"></div>')
    for file in ("style.css", "session-tools.css", "cloud.css"):
        page.add_style_tag(path=STATIC / file)
    for file in ("markdown-it.min.js", "katex.min.js", "research-text.js", "cloud.js"):
        page.add_script_tag(path=STATIC / file)

    def mount(data):
        page.evaluate("""data => cloudDashboard.mount(document.querySelector("#host"), data,
                         {onMac: () => window.showSetup = true})""", data)

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    mount(DATA)
    fits()
    expect(page.locator(".rc-study")).to_have_count(3)
    page.get_by_role("button", name="Mac setup").click()
    assert page.evaluate("window.showSetup")
    reader = page.locator(".rc-reader")
    page.locator(".rc-study").first.click()
    page.locator(".rc-result").first.click()
    expect(reader.locator(".research-text strong")).to_have_text("Two")
    expect(reader.locator("img")).to_have_count(0)
    reader.locator("summary").click()
    expect(reader.locator(".rc-source")).to_contain_text("Boundary")
    fits()
    with page.expect_download() as event:
        page.get_by_role("button", name="Download Markdown").click()
    assert event.value.path().read_text() == REPORT
    page.get_by_role("button", name="Back to study").click()
    if width <= 760:
        page.get_by_role("button", name="Back to list").click()
    page.get_by_role("button", name="In review,").click()
    expect(page.locator(".rc-study")).to_have_count(1)
    page.locator(".rc-study").click()
    expect(reader).to_contain_text("Review is pending")
    page.get_by_role("button", name="Reports,").click()
    page.locator(".rc-study").last.click()
    expect(reader).to_contain_text("A saved answer.")
    expect(reader).not_to_contain_text("0 sources")
    expect(reader).not_to_contain_text("Synthesis")
    page.get_by_role("button", name="Findings,").click()
    field = page.get_by_role("searchbox")
    field.fill("Alex")
    mount(DATA)
    expect(page.get_by_role("searchbox")).to_have_value("Alex")
    expect(page.locator(".rc-study")).to_have_count(1)
    field.fill("unmatched-string")
    page.get_by_role("button", name="Clear search").click()
    expect(page.locator(".rc-study")).to_have_count(1)
    mount(dict(DATA, studies=[], project="other"))
    expect(page.locator(".rc-empty")).to_contain_text("Your research will appear here")
    expect(page.locator("#host")).not_to_contain_text("Alex")
    fits()
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            for width in (1380, 375):
                check(browser, width)
        finally:
            browser.close()
    print("Read-only portfolio, review counts, saved answers, accepted sources and report export passed.")
