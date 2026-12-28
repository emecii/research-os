"""Run from repo root with PYTHONPATH=. after the Mac build."""
from pathlib import Path
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from lab_access import issue
from server import make_server, tasks
from checks.offline_ui import BRIDGE

def run(browser,db,origin):
    owner=issue(db,"reviews","Researcher","researcher")
    def call(endpoint,body=None):
        return tasks(db,"/api/"+endpoint,body,"Bearer "+owner,True)
    links=[]
    def bridge(req):
        action=req["action"]
        if action=="publish":
            call("publications",{k:req[k] for k in ("id","title","text")})
            return {"ok":True}
        if action=="reviews":
            return call("publications/reviews")
        result=call("publications/"+action,{"id":req["id"]})
        if action=="review-create":
            links.append(origin+"/review.html#"+result["token"])
            return {"copied":True}
        return result
    p=browser.new_page()
    p.set_default_timeout(5000)
    p.expose_function("reviewTest",bridge)
    p.add_init_script(BRIDGE+"""
    const bridge=window.webkit.messageHandlers.studio, old=bridge.postMessage;
    bridge.postMessage=r=>["publish","reviews","review-create","review-revoke"].includes(r.action)?reviewTest(r):old(r);
    """)
    p.goto((Path(".runs/Research OS.app/Contents/Resources/offline/index.html").resolve()).as_uri())
    p.fill("#draft","## Findings\nOne test. <img src=https://invalid.test>\nPRIVATE-NOTE")
    p.click("#note")
    def click(name):
        p.get_by_role("button",name=name,exact=True).first.click()
    p.click("#sync")
    with p.expect_file_chooser() as fc: click("Share progress file…")
    fc.value.set_files({"name":"private-path.md","mimeType":"text/markdown","buffer":b"# Code Intelligence\nPreliminary observations"})
    expect(p.get_by_label("Dashboard title")).to_have_value("Code Intelligence")
    expect(p.get_by_label("Result to share")).to_have_value("# Code Intelligence\nPreliminary observations")
    assert not links and not call("publications")
    p.click("#close")
    click("Share result…")
    p.get_by_label("Result to share").fill("## Findings\nOne test. <img src=https://invalid.test>")
    click("Send to dashboard")
    click("Create review link…")
    expect(p.locator(".review-success")).to_be_visible()
    g=browser.new_page(viewport={"width":375,"height":800})
    requests=[]
    g.on("request",lambda req:requests.append(req.url))
    g.goto(links[-1])
    expect(g.locator("article h2")).to_have_text("Findings")
    assert "PRIVATE-NOTE" not in g.inner_text("body") and not g.locator("img").count()
    assert "#" not in g.url and all(u.startswith(origin) and "ros_review" not in u for u in requests)
    assert g.evaluate("document.documentElement.scrollWidth<=innerWidth && !localStorage.length && !sessionStorage.length")
    g.fill("#text","Test noise <script>alert(1)</script>")
    g.click("#send")
    expect(g.locator("#thread")).to_contain_text("Test noise")
    click("Refresh comments")
    expect(p.locator(".guest-comment")).to_contain_text("Test noise")
    assert "Test noise" not in p.evaluate("JSON.stringify(saved)")
    click("Replace link…")
    expect(p.locator(".review-success")).to_be_visible()
    assert len(links)==2
    g.goto(links[0])
    expect(g.locator("#notice")).to_contain_text("expired")
    g.goto(links[1])
    expect(g.locator("#count")).to_have_text("Comments · 0")
    click("Revoke link")
    expect(p.locator(".guest-panel")).to_contain_text("Guest access closed")
    g.fill("#text","Late feedback")
    g.click("#send")
    expect(g.locator("#notice")).to_contain_text("expired")
    assert len(call("publications/reviews")["reviews"][0]["comments"])==1

    from uuid import uuid4
    remote=str(uuid4())
    call("publications",dict(id=remote,title="Other device",text="Remote private text"))
    call("publications/review-create",dict(id=remote))
    click("Refresh comments")
    expect(p.get_by_text("Other device",exact=True)).to_be_visible()
    assert "Remote private text" not in p.inner_text("body")
    click("Draft update…")
    expect(p.get_by_label("Result to share")).to_have_value("## Findings\nOne test. <img src=https://invalid.test>")
    assert "Test noise" not in p.inner_text("body")
    assert len(call("publications"))==2 and len(links)==2

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        db=d+"/test.db"
        with make_server(0,db,True) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            browser=pw.chromium.launch(channel="chrome")
            try: run(browser,db,"http://127.0.0.1:"+str(srv.server_port))
            finally:
                browser.close()
                srv.shutdown()
    print("Guest review and Studio UI passed.")
