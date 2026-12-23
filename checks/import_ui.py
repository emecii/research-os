"""Exercise both transcript formats using synthetic histories and no provider calls."""
import json
import sys
from pathlib import Path
import tempfile
import threading
from playwright.sync_api import TimeoutError as BrowserTimeout, expect, sync_playwright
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
        modal.get_by_label("Choose session JSONL").set_input_files({
            "name": "private-path.jsonl", "mimeType": "application/json",
            "buffer": "\n".join(map(json.dumps, lines)).encode(),
        })

    # Folder permission is explicit, transient and independent of provider login.
    # The fixtures contain searchable titles, duplicate IDs from subagents and an
    # unrelated file that must not be listed or included in a request.
    pg.get_by_role("button", name="Import session", exact=True).click()
    pg.set_viewport_size({"width":320,"height":790})
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        folder = Path(tmp)
        sid = "01937c20-0123-7000-8123-0123456789ab"
        cid = "abcd1234-1234-4234-8234-1234567890ab"
        (folder / "2026").mkdir()
        (folder / "2026" / ("rollout-2026-12-22T11-11-23-" + sid + ".jsonl")).write_text(
            "\n".join(map(json.dumps, [
                {"type":"session_meta", "payload":{"id":sid}},
                {"type":"event_msg","payload":{"type":"user_message","message":"Estimate weather bias"}},
                {"type":"event_msg","payload":{"type":"agent_message","message":"Compare station data"}},
            ])))
        (folder / (cid + ".jsonl")).write_text("\n".join(map(json.dumps, [
            {"type":"user","sessionId":cid,"message":{"role":"user","content":"PRIVATE unselected message"}},
            {"type":"assistant","sessionId":cid,"message":{"role":"assistant","content":"Count the events"}},
            {"type":"custom-title","customTitle":"Study return periods"},
        ])))
        (folder / "unrelated.jsonl").write_text("PRIVATE unrelated history")
        (folder / "subagents").mkdir()
        (folder / "subagents" / (cid + ".jsonl")).write_text("PRIVATE subagent")
        for n in range(5):
            (folder / f"abcd1234-1234-4234-8234-{n:012d}.jsonl").write_text(
                json.dumps({"type":"user","message":{"role":"user","content":"Long conversation title " * 6}}))
        directory = modal.get_by_label("Local history folder")

        def select_folder():
            with pg.expect_file_chooser() as event:
                modal.get_by_role("button", name="Choose session folder").click()
            chooser = event.value
            assert chooser.is_multiple() and chooser.element.evaluate("el => el.webkitdirectory")
            try:
                chooser.set_files(folder, timeout=10000)
            except BrowserTimeout:
                # Linux headless Chrome may never dispatch a native directory
                # selection. Still exercise the real change handler and worker.
                if sys.platform != "linux":
                    raise
                if modal.locator(".import-recent").count():
                    return
                print("Linux native directory selection timed out. Testing browser FileList fixture.")
                entries = [[str(f.relative_to(folder)), f.read_text()]
                           for f in folder.rglob("*.jsonl")]
                directory.evaluate("""(input, entries) => {
                    const transfer = new DataTransfer();
                    for (const [path,text] of entries) {
                        const file = new File([text],path.split("/").pop());
                        Object.defineProperty(file,"webkitRelativePath",{value:"fixture/"+path});
                        transfer.items.add(file);
                    }
                    input.files = transfer.files;
                    input.dispatchEvent(new Event("change", {bubbles:true}));
                }""", entries)

        select_folder()
        expect(modal.locator(".import-recent")).to_have_count(7)
        expect(modal.locator(".import-recents")).to_contain_text("Study return periods")
        expect(modal.locator(".import-recents")).to_contain_text("Untitled Codex session")
        expect(modal.locator(".import-recents")).not_to_contain_text("Estimate weather bias")
        expect(modal.locator(".import-recents")).not_to_contain_text("Long conversation title")
        opts = modal.get_by_role("button", name="Show first messages")
        expect(opts).to_have_attribute("aria-pressed", "false")
        query = modal.get_by_label("Search by title or session ID")
        query.fill("weather bias")
        expect(modal.locator(".import-recent")).to_have_count(0)
        query.fill("")
        opts.click()
        expect(modal.locator(".import-recents")).to_contain_text("Estimate weather bias")
        expect(modal.locator(".import-recents")).to_contain_text("Long conversation title")
        expect(modal.get_by_role("button", name="Hide first messages")).to_have_attribute("aria-pressed", "true")
        # Keep a direct reference to the row that will be detached by search.
        detached = modal.get_by_text("Estimate weather bias", exact=True).element_handle()
        query.fill("weather bias")
        expect(modal.locator(".import-recent")).to_have_count(1)
        query.fill("return periods")
        assert not detached.evaluate("el => el.isConnected")
        modal.get_by_role("button", name="Hide first messages").click()
        expect(query).to_have_value("")
        expect(modal.locator(".import-recents")).to_contain_text("Study return periods")
        assert "Estimate weather bias" not in detached.text_content()
        expect(modal.locator(".import-recents")).not_to_contain_text("Long conversation title")
        query.fill("weather bias")
        expect(modal.locator(".import-recent")).to_have_count(0)
        query.fill("")
        # Cancel while indexing. A late worker result must not expose content.
        modal.evaluate("""d => {
            const control = d.querySelector('.import-disclosure button');
            control.click(); control.click();
        }""")
        expect(modal.locator(".import-folder [role=status]")).to_contain_text("On this device")
        expect(modal.locator(".import-recents")).not_to_contain_text("Estimate weather bias")
        opts.click()
        expect(modal.locator(".import-recents")).to_contain_text("Estimate weather bias")
        assert "PRIVATE" not in modal.inner_text()
        assert modal.evaluate("d => d.scrollWidth <= d.clientWidth")
        # A scrollable mobile list must not squeeze session titles into metadata.
        assert modal.locator(".import-recent").evaluate_all(
            "rows => rows.every(row => row.querySelector('strong').getBoundingClientRect().bottom <= "
            "row.querySelector('small').getBoundingClientRect().top)")
        query = modal.get_by_label("Search by title or session ID")
        query.fill(sid)
        expect(modal.locator(".import-recent")).to_have_count(1)
        modal.get_by_text("Estimate weather bias", exact=True).click()
        expect(modal.locator(".import-review strong")).to_contain_text("Codex · 2 messages")
        expect(modal.locator("input[type=checkbox]:checked")).to_have_count(0)
        modal.locator("input[type=checkbox]").first.check()
        modal.get_by_text("Back to recent sessions").click()
        query.fill("RETURN periods")
        expect(modal.locator(".import-recent")).to_have_count(1)
        modal.get_by_text("Study return periods", exact=True).click()
        expect(modal.locator(".import-review strong")).to_contain_text("Claude Code · 2 messages")
        expect(modal.locator("input[type=checkbox]:checked")).to_have_count(0)
        modal.get_by_text("Back to recent sessions").click()
        query.fill("")
        modal.get_by_label("Filter local sessions").select_option(label="Codex")
        expect(modal.locator(".import-recent")).to_have_count(1)
        modal.get_by_text("Forget folder", exact=True).click()
        expect(modal.locator(".import-recent")).to_have_count(0)
        assert directory.evaluate("el => !el.files.length")
        select_folder()
        expect(modal.locator(".import-recents")).to_contain_text("Study return periods")
        expect(opts).to_have_attribute("aria-pressed", "false")
        expect(modal.locator(".import-recents")).not_to_contain_text("Estimate weather bias")
        assert not posts
    modal.get_by_text("Cancel", exact=True).click()
    pg.set_viewport_size({"width":390,"height":844})
    # A current Codex rollout may contain internal context, duplicate streams,
    # attachments and hundreds of messages. The browser must search beyond the tail.
    pg.get_by_role("button", name="Import session", exact=True).click()
    modal.locator("summary").click()
    sid = "01937c20-0123-7000-8123-0123456789ab"
    modal.get_by_label("Codex session ID").fill(sid)
    expect(modal.locator("code")).to_contain_text(".codex/sessions/")
    rows = [{"type": "session_meta", "payload": {"id": sid}}]
    for i in range(92):
        role = "UserMessage" if i % 2 == 0 else "AgentMessage"
        text = "earliest reference /Users/example/private.txt" if i == 0 else f"Later turn {i}"
        rows.append({"type":"event_msg","payload":{"type":"item_completed","item":{
            "type":role, "phase":"final_answer", "content":[{"type":"text","text":text}]}}})
    rows.append({"type":"response_item","payload":{"type":"message","role":"user",
        "content":[{"type":"input_text","text":"<codex_internal_context>SECRET"}]}})
    choose(rows[1:])
    expect(modal.locator(".error")).to_contain_text("does not match")
    choose(rows)
    expect(modal.locator(".import-review strong")).to_contain_text("92 messages")
    search = modal.get_by_label("Search the full conversation")
    search.fill("earliest reference")
    expect(modal.locator("textarea")).to_have_count(1)
    modal.locator("input[type=checkbox]").first.check()
    modal.get_by_text("Mask local paths").click()
    expect(modal.locator("textarea")).to_have_value("earliest reference [local path]")
    search.fill("SECRET")
    expect(modal.locator("textarea")).to_have_count(0)
    modal.get_by_label("Next step").select_option(index=2)
    modal.get_by_text("Continue to setup", exact=True).click()
    assert "acceptance criteria" in modal.locator("[name=prompt]").input_value()
    modal.get_by_text("Cancel", exact=True).click()
    assert not posts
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
    print("Local folder search, both agent imports, disclosure, reload and delegation passed.")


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
