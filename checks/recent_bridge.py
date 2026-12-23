"""Exercise the packaged Mac integration with a temporary board and no real account."""
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from playwright.sync_api import sync_playwright, expect
from lab_access import issue
from server import make_server, tasks


def check():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        db = Path(tmp) / "local.db"
        member = issue(db, "test", "Professor", "lead")
        with make_server(0, db, True) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                page = browser.new_page()
                page.set_default_timeout(6000)
                origin = f"http://127.0.0.1:{server.server_port}"
                script = Path("desktop/recent-bridge.js").read_text().replace("https://107.170.16.15", origin)
                page.add_init_script("""
                window.webkit = {messageHandlers:{researchOS:{postMessage: async ({action}) => {
                    if (action === 'recent') return window.testChoice;
                    if (action === 'start') throw Error('Provider calls disallowed in test');
                    return {python:true,codex:true,claude:true,sessions:[],states:{}};
                }}}};
                """ + script)
                page.goto(origin + "/?view=sessions")
                page.fill("#token", member)
                page.click("#login button")
                launch = page.get_by_role("button", name="Continue existing research",exact=True)
                page.evaluate("window.testChoice = {browse:true}")
                launch.click()
                expect(page.locator(".import-flow")).to_be_visible()
                page.locator(".import-flow").get_by_text("Cancel",exact=True).click()
                for source, target in (("codex", "claude"), ("claude", "codex")):
                    chosen = {"provider": source, "messages": [{"role":"assistant","text":"Approved text"}],
                              "title":"Local example", "question":"Review this evidence"}
                    page.evaluate("value => {window.testChoice = value}", chosen)
                    launch.click()
                    modal = page.locator(".rs-dialog[open]")
                    expect(modal.locator("[name=title]")).to_have_value(chosen["title"])
                    expect(modal.locator("[name=prompt]")).to_have_value(chosen["question"])
                    modal.locator("[name=harness]").select_option(target)
                    modal.get_by_label("Start on this Mac").uncheck()
                    modal.get_by_role("button",name="Import session",exact=True).click()
                    expect(modal).to_have_count(0)
                    expect(page.locator(".rs-thread")).to_contain_text("Approved text")
                    saved = tasks(db,"/api/sessions",None,"Bearer "+member,True)["sessions"]
                    assert any(s["harness"] == target and s["messages"][0]["imported_from"] == source
                               and s["messages"][1]["text"] == chosen["question"] for s in saved)
            finally:
                browser.close()
                server.shutdown()
    print("Recent conversations → setup, both cross-agent directions and file fallback passed.")


if __name__ == "__main__":
    check()
