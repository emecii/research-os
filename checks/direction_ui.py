"""Run from repo root via PYTHONPATH=. python3 checks/direction_ui.py."""
import json
from pathlib import Path
from shutil import copy, copytree
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from checks.offline_ui import BRIDGE


def exercise(browser, url, width):
    page = browser.new_page(viewport=dict(width=width, height=760))
    errors = []
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
    page.add_init_script(BRIDGE)
    page.goto(url)

    def press(name):
        page.get_by_role("button", name=name, exact=True).first.click()

    def check():
        assert not errors, errors
        assert page.evaluate("""() => {
            const sheet = document.querySelector('#sheet');
            return sheet.scrollWidth <= sheet.clientWidth && document.documentElement.scrollWidth <= innerWidth;
        }""")

    def rate(scores, notes="", resolve=False):
        press("Record review")
        if page.locator(".north-link").count():
            press("Start with best scores")
        for index, score in enumerate(scores):
            page.locator(".north-rubric select").nth(index).select_option(str(score))
        page.get_by_label("New review notes").fill(notes)
        if resolve:
            page.get_by_label("major · Test remaining").check()
        page.get_by_label("Evidence for this assessment").fill("Experiment 4")
        page.get_by_label("Same question").check()
        check()
        press("Save review")
        expect(page.locator("#sheet-title")).to_have_text("Research direction")
        check()

    page.fill("#draft", "When can compact code replace a model?")
    page.click("#note")
    press("Project")
    press("Set North Star")
    assert page.get_by_label("Original objective").input_value().startswith("When")
    page.get_by_label("Research plan").fill("Run Atari and compare latency with matched budgets.")
    press("Save North Star")
    rate([4, 2, 2, 1, 2], "Major: Test remaining")
    rate([4, 2, 3, 1, 2], resolve=True)
    expect(page.locator("#fields")).to_contain_text("2 of 2 weighted points resolved")
    rate([4, 2, 3, 1, 2])
    rate([4, 3, 2, 1, 2])
    rate([4, 2, 3, 1, 2])
    expect(page.locator("#fields")).to_contain_text("Decision needed")
    page.get_by_label("What should change").fill("Change the test")
    press("Keep original direction")
    press("Branch from best")
    page.get_by_label("Branch name").fill("Theory")
    press("Create branch")
    assert page.evaluate("window.flushStudio()")
    saved = page.evaluate("window.saved")
    child, parent = saved["state"]["sessions"]
    assert child["steering"]["branch"] == "Theory"
    assert child["steering"]["parent"]["checkpoint"] == parent["steering"]["rounds"][1]["id"]
    assert child["messages"][0]["text"].endswith("Experiment 4")
    assert not child["steering"]["rounds"]
    assert set(page.evaluate("calls.map(c=>c.action)")) == {"load", "save"}
    page.add_init_script("window.initial=" + json.dumps(saved))
    page.reload()
    page.click("#direction")
    press("Parent · "+parent["title"])
    page.click("#direction")
    expect(page.locator("#fields")).to_contain_text("Direction confirmed")
    check()
    page.close()
    print(width, "Review history, decision, branch and reload passed.")


def main():
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        assets = Path(temp) / "offline"
        copytree("desktop/offline", assets)
        for file in ("static/delegation.js", "desktop/continuation.js", "static/session-import.js",
                     "static/research-text.js", "static/markdown-it.min.js", "static/katex.min.js"):
            copy(file, assets)
        browser = pw.chromium.launch(channel="chrome")
        for width in (1060, 390):
            exercise(browser, (assets / "index.html").as_uri(), width)
        browser.close()


if __name__ == "__main__":
    main()
