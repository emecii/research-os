"""Exercise remote routing, token exchange and a simulated Google redirect in Chrome."""
import json
import tempfile
import threading
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from server import make_server, tasks


def check(browser, origin, token, local=None):
    page = browser.new_page(viewport={"width":1280,"height":840})
    page.set_default_timeout(8000)
    errors, paths = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: paths.append(urlsplit(req.url).path))
    if local:
        def route(r):
            req = r.request
            target = local + req.url[len(origin):]
            response = r.fetch(url=target, headers={**req.headers, "origin":local})
            r.fulfill(response=response)
        page.route(origin+"/**", route)
    page.goto(origin+"/?view=sessions&session=65")
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#google")).not_to_be_visible()
    assert page.url == origin+"/dashboard.html"
    page.fill("#token",token)
    page.click("#login button")
    expect(page.locator(".rc-overview")).to_be_visible()
    assert page.evaluate("sessionStorage.getItem('ros-dashboard').startsWith('ros_view_')")
    assert token not in page.evaluate("JSON.stringify(sessionStorage)")
    assert page.evaluate("""async () => (await fetch('/api/sessions', {
        headers:{Authorization:'Bearer '+sessionStorage.getItem('ros-dashboard')}})).status""")==401
    assert paths.count("/api/sessions")==1 and "/api/tasks" not in paths
    assert not set(paths).intersection({"/sessions.js","/board.js","/desktop-launch.js","/session-tools.js"})
    page.locator('[data-section="Reports"]').click()
    expect(page.locator(".rc-reader")).to_contain_text("Paired result")
    assert "PRIVATE" not in page.locator("body").inner_text()
    page.get_by_role("button",name="Mac setup").click()
    expect(page.locator("#install")).to_be_visible()
    page.click("#close")
    page.set_viewport_size({"width":375,"height":800})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#logout")
    expect(page.locator("#welcome")).to_be_visible()
    assert not page.locator("#results").inner_text()
    assert not errors, errors
    if local:
        # No communication with Google. Fail closed on an unrelated redirect.
        page.goto(origin+"/?state=wrong&code=unused")
        expect(page.locator("#login-error")).to_contain_text("expired")
        assert not any(p.endswith("/exchange") for p in paths)
        page.route("**/api/auth/google",lambda r:r.fulfill(json={"enabled":True}))
        page.route("**/api/auth/google/start",lambda r:r.fulfill(json={
            "state":"sample","verifier":"secret","url":"https://accounts.google.com/test"}))
        page.route("https://accounts.google.com/test",lambda r:r.fulfill(
            status=302,headers={"Location":origin+"/?state=sample&code=returned"}))
        def exchange(r):
            assert json.loads(r.request.post_data)==dict(state="sample",verifier="secret",code="returned")
            r.fulfill(json={"token":"ros_web_sample"})
        page.route("**/api/auth/google/exchange",exchange)
        page.route("**/api/dashboard",lambda r:r.fulfill(json=dict(name="Google member",project="Lab",studies=[])))
        page.reload()
        page.click("#google")
        expect(page.locator("#identity")).to_have_text("Google member")
        assert "secret" not in page.evaluate("JSON.stringify(sessionStorage)")
        assert "returned" not in page.url
    page.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        db=folder+"/test.db"
        with make_server(0,db,True) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            token=issue(db,"pilot","Professor","lead")
            def call(route,data,key=token):
                return tasks(db,"/api/"+route,data,"Bearer "+key,True)
            s=call("sessions",dict(title="Minimal execution check",prompt="PRIVATE",model="demo",harness="codex"))
            prefix=f"sessions/{s['id']}/"
            k=call(prefix+"key",{})["token"]
            job=call(prefix+"poll",{},k)["job"]
            call(prefix+"finish",dict(lease=job["lease"],text="Paired result",done=True),k)
            call(prefix+"dashboard",dict(message_id=2,visible=True))
            browser=pw.chromium.launch(channel="chrome")
            try:
                check(browser,"https://research.test",token,f"http://127.0.0.1:{srv.server_port}")
            finally:
                browser.close()
                srv.shutdown()
    print("Results-only cloud, scoped login, save, sign-out and simulated Google redirect passed.")
