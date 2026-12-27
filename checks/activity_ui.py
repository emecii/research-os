"""M48 runner events in task queue and direct chat. No live provider calls."""
import json
from pathlib import Path
import shutil
import tempfile

from playwright.sync_api import expect, sync_playwright

from roundtrip_ui import Client, ROOT, issue, live_progress


def exercise(browser, folder):
    local = folder / "offline"
    shutil.copytree(ROOT / "desktop/offline", local)
    shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
    for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
        shutil.copyfile(ROOT / "static" / name, local / name)
    url = (local / "index.html").as_uri()
    live_progress(browser, url, folder / "live.db")
    db = folder / "chat.db"
    c = Client(browser, url, db, issue(db, "chat", "Professor", "lead"), professor=True)
    p = c.page
    p.evaluate("""() => {
      const handler=window.webkit.messageHandlers.studio;
      const original=handler.postMessage;
      handler.postMessage=req=>req.action==="native"?
        new Promise(resolve=>window.chat={req,resolve}):original(req);
    }""")
    p.fill("#draft", "A private question")
    p.click("#agent")
    p.wait_for_function("!!window.chat")
    p.evaluate("""()=>{
      const id=chat.req.activityId;
      studioChatActivity("other","command");
      studioChatActivity(id,"opened");
      studioChatActivity(id,"SECRET path");
      studioChatActivity(id,"sandbox");
      studioChatActivity(id,"receiving");
      studioChatActivity(id,"receiving");
    }""")
    log = p.locator(".runner-console [role=log]")
    expect(log).to_contain_text("Read-only sandbox confirmed")
    expect(log).not_to_contain_text("SECRET")
    expect(log).not_to_contain_text("Command started")
    expect(log).not_to_contain_text("private question")
    expect(log.get_by_text("Response streaming", exact=True)).to_have_count(1)
    p.evaluate("id=>chat.resolve({text:'Final answer',sessionId:id})",c.thread)
    expect(p.locator("#draft")).to_have_value("")
    expect(log).to_have_count(0)
    assert p.evaluate("typeof window.studioChatActivity") == "undefined"
    assert "activityId" not in json.dumps(c.vault)
    # Test a long, silent turn without delaying CI or introducing fake app timers.
    p.evaluate("""()=>{
      const element=(tag,text="",cls="")=>{
        const e=document.createElement(tag);e.textContent=text;e.className=cls;return e;
      };
      const task={id:"one",provider:"codex"};
      window.sample={tasks:[task]};
      const stream=StudioActivity.mount(sample,{codex:"Codex"},element,true);
      document.body.append(stream.node);
      for(let i=0;i<130;i++) stream.push(task,i%2?"activity":"receiving");
      stream.push(task,"SECRET");
      stream.tick(task,Date.now()+34000);
    }""")
    expect(log.locator(":scope > div")).to_have_count(120)
    expect(p.locator(".runner-since")).to_contain_text("No new event for 34s")
    saved = p.evaluate("sample.activity")
    assert len(saved) == 120 and all(set(e)=={"at", "code", "taskId"} for e in saved)
    assert "SECRET" not in json.dumps(saved)
    assert not c.errors, c.errors
    c.ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, Path(folder))
        finally:
            browser.close()
    print("Activity passed. Queue, direct chat, idle, stale event, size and privacy checks with simulated providers.")
