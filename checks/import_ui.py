"""Exercise both transcript formats using synthetic histories and no provider calls."""
import json
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server


def check(origin, browser, token):
    pg = browser.new_page(viewport={"width": 390, "height": 844})
    pg.set_default_timeout(6000)
    posts, errors = [], []
    pg.on("pageerror", lambda error: errors.append(str(error)))
    pg.on("request", lambda r: posts.append(r.post_data) if r.method == "POST" else None)
    pg.goto(origin + "/?view=sessions")
    pg.fill("#token", token)
    pg.click("#login button")
    modal = pg.locator(".rs-dialog[open]")

    def choose(lines):
        modal.locator("input[type=file]").set_input_files({
            "name": "private-path.jsonl", "mimeType": "application/json",
            "buffer": "\n".join(map(json.dumps, lines)).encode(),
        })

    for source, target in [("codex", "claude"), ("claude", "codex")]:
        count = len(posts)
        pg.get_by_role("button", name="Import session", exact=True).click()
        choose([{"type": "system", "message": "SECRET"}])
        expect(modal.locator(".error")).to_contain_text("No conversation")
        if source == "codex":
            choose([
                {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": "duplicate"}]}},
                {"type": "event_msg", "payload": {"type": "user_message", "message": "SECRET"}},
                {"type": "event_msg", "payload": {"type": "agent_message", "message": "## Task 1 — Proof"}},
                {"type": "event_msg", "payload": {"type": "agent_message", "phase": "commentary", "message": "SECRET"}},
                {"type": "event_msg", "payload": {"type": "user_message", "message": "Exclude this"}},
            ])
        else:
            choose([
                {"type": "user", "message": {"role": "user", "content": "SECRET"}},
                {"type": "assistant", "message": {"role": "assistant", "content": [
                    {"type": "thinking", "thinking": "SECRET"},
                    {"type": "text", "text": "## Task 1 — Proof"},
                    {"type": "tool_use", "input": "SECRET"}]}},
                {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "SECRET"}]}},
                {"type": "user", "message": {"role": "user", "content": "Exclude this"}},
            ])
        expect(modal.locator("textarea")).to_have_count(3)
        assert modal.evaluate("d => d.scrollWidth <= d.clientWidth")
        modal.locator("textarea").first.fill("Test the proof")
        modal.locator("input[type=checkbox]").nth(0).check()
        modal.locator("input[type=checkbox]").nth(1).check()
        modal.get_by_text("Continue to setup").click()
        modal.locator("[name=harness]").select_option(target)
        if source == "codex":
            modal.locator("[name=prompt]").fill("Generalize to N")
        assert len(posts) == count
        modal.get_by_role("button", name="Import session").click()
        expect(pg.locator(".rs-agent header").first).to_contain_text(
            ("Codex" if source == "codex" else "Claude Code") + " · imported")
        assert len(posts) == count + 1
        assert all(word not in posts[-1] for word in ("SECRET", "private-path", "Exclude this", "duplicate"))
        assert json.loads(posts[-1])["harness"] == target
        expect(pg.locator(".rs-agent .rs-delegate")).to_have_count(1)
        pg.reload()
        expect(pg.locator(".rs-agent header").first).to_contain_text("imported")
    assert not errors, errors
    pg.close()
    print("Codex → Claude and Claude → Codex imports, disclosure, reload and delegation passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        db = tmp + "/test.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                check(f"http://127.0.0.1:{srv.server_port}", browser, issue(db, "test", "Lead", "lead"))
            finally:
                browser.close()
                srv.shutdown()
