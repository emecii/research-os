"""Exercise the actual packaged web assets with a synthetic native bridge in Chrome."""
import json
from pathlib import Path
import shutil
import tempfile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
BRIDGE = """
window.calls=[]; window.linked=false; window.failSave=false; window.failure=true;
window.webkit={messageHandlers:{studio:{postMessage:async req=>{
  window.calls.push(req);
  switch(req.action){
    case "load":return window.initial || {state:null,revision:0};
    case "save":
      if(window.failSave)throw Error("Simulated full disk");
      if(req.revision !== (window.saved?.revision||window.initial?.revision||0))throw Error("Stale save");
      await new Promise(r=>setTimeout(r,5));
      window.saved={state:req.state,revision:req.revision+1};
      return {revision:req.revision+1};
    case "status":return {python:true,codex:true,claude:true,apple:true,linked:window.linked};
    case "link":window.linked=true;return {linked:true};
    case "unlink":window.linked=false;return {linked:false};
    case "run":return {text:"## Paired result\\n\\nTwo gains. <img src='https://invalid.test/api'>"};
    case "native":return {text:"Native reply from "+req.provider,sessionId:req.provider==="codex"?"codex-thread":"claude-thread"};
    case "checkpoint":return {sessionId:req.provider+"-thread",provider:req.provider,checkpoint:"Earlier findings",
      messageCount:193,history:[{index:4,role:"user",text:"Original decision"}],
      evidence:[{path:"results.csv",bytes:321,sha256:"abc"}],prompt:"Verified input for review "+req.question};
    case "recent":return window.choice || {title:"Study B",provider:"claude",messages:[{role:"assistant",text:"Previous answer"}],question:"Check this."};
    case "publish":if(window.failure) throw Error("No connection");return {ok:true};
    case "remove":return {ok:true};
    case "reviews":return {reviews:[]};
    case "lab":return true;
    default:throw Error("Unexpected call "+req.action);
  }
}}}};
"""


def exercise(browser, page_url):
    errors = []
    def open_page(saved=None):
        page = browser.new_page(viewport={"width":1120,"height":760})
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
        page.set_default_timeout(4200)
        page.add_init_script("window.initial="+json.dumps(saved)+";\n"+BRIDGE)
        page.goto(page_url)
        expect(page.locator("#studio")).to_be_visible()
        assert page.evaluate("window.studioReady")
        return page
    def press(text):
        page.get_by_role("button",name=text,exact=True).first.click()
    def close():
        page.locator("#close").click()
    def flush():
        assert page.evaluate("window.flushStudio()")
        return page.evaluate("window.saved")
    def calls(action):
        return page.evaluate("a=>calls.filter(r=>r.action===a)",action)

    page = open_page()
    page.fill("#draft","## PRIVATE\nDraft")
    page.fill("#draft","## PRIVATE\nPrivate note")
    expect(page.locator("#save")).to_have_text("Encrypted on this Mac")
    assert len(calls("save")) == 1
    page.click("#preview")
    expect(page.locator("#fields h2")).to_have_text("PRIVATE")
    close()
    page.click("#note")
    press("Edit")
    page.get_by_label("Note",exact=True).fill("## PRIVATE\nEdited note")
    press("Save changes")
    page.fill("#draft","Does the check work?")
    state = flush()
    assert set(c["action"] for c in page.evaluate("window.calls"))=={"load","save"}
    page.close()
    page = open_page(state)
    expect(page.locator("#draft")).to_have_value("Does the check work?")
    expect(page.locator("#messages")).to_contain_text("Edited note")
    page.click("#agent")
    assert not calls("run")
    page.locator("#fields select").select_option("codex")
    press("Send question")
    expect(page.locator("#messages")).to_contain_text("Two gains.")
    assert calls("run")[0]["messages"] == [{"role":"user","text":"Does the check work?"}]
    assert not page.locator("img").count()
    page.locator(".entry").last.get_by_role("button",name="Share result…").click()
    expect(page.get_by_label("Dashboard title")).to_have_value("Research result")
    page.get_by_label("Dashboard title").fill("Public title")
    page.get_by_label("Result to share").fill("Edited evidence")
    press("Save for later")
    expect(page.locator("#fields")).to_contain_text("Waiting to send")
    assert not calls("publish") and not calls("link")
    press("Send now")
    expect(page.locator("#problem")).to_contain_text("No connection")
    record = calls("publish")[0]
    assert set(record) == {"action","title","text","id"}
    assert record["text"] == "Edited evidence" and record["title"] == "Public title"
    state = flush()
    page.close()
    page = open_page(state)
    page.click("#sync")
    expect(page.locator("#fields")).to_contain_text("Delivery unconfirmed")
    assert not calls("publish")
    page.evaluate("window.failure=false")
    press("Retry delivery")
    expect(page.locator("#fields")).to_contain_text("On dashboard")
    assert calls("publish")==[record]
    close()
    page.click("#manage")
    press("Delete research")
    press("Delete from this Mac")
    page.click("#sync")
    expect(page.locator("#fields")).to_contain_text("Public title")
    press("Remove…")
    press("Remove from dashboard")
    expect(page.locator("#fields")).to_contain_text("Use Share result")
    assert calls("remove") == [{"action":"remove","id":record["id"]}]
    close()
    page.click("#import")
    expect(page.locator("#sheet")).to_be_hidden()
    expect(page.locator("#messages")).to_contain_text("Previous answer")
    expect(page.locator("#messages")).not_to_contain_text("Prior question")
    expect(page.locator("#draft")).to_have_value("Check this.")
    page.click("#agent")
    page.locator("#fields [type=checkbox]").check()
    press("Send question")
    expect(page.locator("#messages")).to_contain_text("Paired result")
    assert calls("run")[0]["harness"]=="apple"
    assert len(calls("run")[0]["messages"])==2
    def brief(records):
        return page.evaluate("raw=>continuationBrief(readSessionLog(raw))",
                             "\n".join(json.dumps(record) for record in records))
    claude = brief([
        {"type":"summary","summary":"Prior observations support a second trial."},
        {"type":"user","message":{"role":"user","content":"Run the trial."}},
        {"type":"assistant","message":{"role":"assistant","content":[
            {"type":"thinking","thinking":"PRIVATE"},{"type":"text","text":"Result available."}]}}
    ])
    assert claude["kind"]=="summary" and "Prior observations" in claude["text"]
    assert "PRIVATE" not in claude["text"]
    codex = brief([
        {"type":"compacted","payload":{"message":"PRIVATE"}},
        {"type":"event_msg","payload":{"type":"user_message","message":"Compare trials."}},
        {"type":"event_msg","payload":{"type":"agent_message","message":
            "Finding with limitations. "*6+" /Users/test/private.txt api_key=PRIVATE"}},
        {"type":"event_msg","payload":{"type":"user_message","message":"Next?"}},
        {"type":"event_msg","payload":{"type":"agent_message","message":"Repeat."}}
    ])
    assert codex["kind"]=="excerpts" and codex["count"]==4
    assert all(x in codex["text"] for x in ("Finding","Next?","Repeat.","[local path]"))
    assert "PRIVATE" not in codex["text"]
    page.evaluate("""window.choice={provider:"codex",sessionId:"unique",title:"RSI",brief:{text:"## Research question\\n\\nDoes the check work?",count:193,kind:"excerpts"}}""")
    page.click("#import")
    expect(page.locator(".recap")).to_contain_text("193 messages")
    expect(page.locator("#sheet")).to_be_hidden()
    page.fill("#draft","Continue the analysis.")
    saved=flush()
    page.click("#import")
    expect(page.locator("#draft")).to_have_value("Continue the analysis.")
    assert len(flush()["state"]["sessions"])==len(saved["state"]["sessions"])
    page.click("#agent")
    expect(page.locator("#fields select")).to_have_value("codex")
    expect(page.locator("#fields input[type=checkbox]")).to_be_checked()
    page.locator("#fields select").select_option("claude")
    expect(page.locator("#fields input[type=checkbox]")).not_to_be_checked()
    close()
    page.click("#agent")
    press("Send question")
    expect(page.locator("#messages")).to_contain_text("Paired result")
    assert len(calls("run")[-1]["messages"])==2
    assert calls("run")[-1]["messages"][0]["text"].endswith("Does the check work?")
    page.evaluate("""window.choice={native:true,provider:"codex",sessionId:"codex-thread",title:"Native test",brief:{text:"A local summary",count:193,kind:"excerpts"}}""")
    page.click("#import")
    expect(page.locator("#route")).to_have_value("codex")
    expect(page.locator("#memory")).to_contain_text("1 file")
    page.click("#memory")
    expect(page.locator("#fields")).to_contain_text("Earlier findings")
    page.get_by_placeholder("Search by question, result or experiment…").fill("decision")
    press("Search history")
    expect(page.locator(".history-hits")).to_contain_text("Original decision")
    close()
    page.fill("#draft","Original question")
    page.click("#agent")
    expect(page.locator("#messages")).to_contain_text("Native reply from codex")
    assert calls("native")[-1]["question"]=="Original question"
    page.fill("#draft","PRIVATE note")
    page.click("#note")
    page.locator("#route").select_option("claude")
    page.fill("#draft","Test transfer")
    page.click("#agent")
    expect(page.locator(".handoff-preview")).to_contain_text("Verified input for review")
    assert len(calls("native"))==1
    page.locator("#controls").get_by_role("button",name="Edit",exact=True).click()
    page.get_by_label("Edit outgoing text").fill("Approved handoff")
    press("Continue with Claude Code")
    expect(page.locator("#messages")).to_contain_text("Native reply from claude")
    assert calls("native")[-1]["question"]=="Approved handoff"
    assert calls("native")[-1]["handoff"]
    expect(page.locator("#mode")).to_contain_text("Resume thread")
    saved=flush()
    page.close()
    page=open_page(saved)
    expect(page.locator("#route")).to_have_value("claude")
    page.fill("#draft","Next question")
    page.click("#agent")
    expect(page.locator("#draft")).to_have_value("")
    assert calls("native")[-1]["question"]=="Next question"
    assert not calls("native")[-1]["handoff"]
    page.click("#create")
    page.get_by_label("Research title").fill("New test")
    press("Create on this Mac")
    page.click("#manage")
    page.get_by_label("Research title").fill("Renamed")
    press("Rename")
    expect(page.locator("#title")).to_have_text("Renamed")
    flush()
    page.evaluate("window.failSave=true")
    page.fill("#draft","Retain unsaved changes.")
    assert not page.evaluate("window.flushStudio()")
    expect(page.locator("#warning")).to_contain_text("Simulated full disk")
    page.evaluate("window.failSave=false")
    page.click("#retry-save")
    expect(page.locator("#warning")).to_be_hidden()
    state = flush()["state"]
    assert not state["publications"]
    assert any(s["draft"]=="Retain unsaved changes." for s in state["sessions"])
    page.set_viewport_size({"width":560,"height":480})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#toggle")
    page.click("#lab")
    press("Open shared lab")
    expect(page.locator("#sheet")).to_be_hidden()
    assert calls("lab") == [{"action":"lab"}]
    assert not errors, errors
    page.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base=Path(tmp)/"offline"
        shutil.copytree(ROOT/"desktop"/"offline",base)
        shutil.copyfile(ROOT/"desktop"/"continuation.js",base/"continuation.js")
        for resource in ("delegation.js","markdown-it.min.js","katex.min.js","research-text.js","session-import.js"):
            shutil.copyfile(ROOT/"static"/resource,base/resource)
        browser=pw.chromium.launch(channel="chrome")
        try:
            exercise(browser,(base/"index.html").as_uri())
        finally:
            browser.close()
    print("Offline library, draft recovery, selective import, local turns, publication queue, retry and removal passed.")
