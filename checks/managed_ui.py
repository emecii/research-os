"""Use actual Studio and dashboard sessions on a temporary lab. Only Supabase is simulated."""
from base64 import urlsafe_b64encode
from hashlib import sha256
import os
import secrets
import sqlite3
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
import managed_auth
from server import make_server


AUTH = "https://demo.supabase.co"
ADDRESS = "invited@example.org"
PUBLISHABLE = "sb_publishable_" + secrets.token_urlsafe(12)
RAW = secrets.token_urlsafe(32)
REFRESH = secrets.token_urlsafe(32)
OTP = "01234567"


def activate(page, personal, wrong=None):
    field = page.locator("#activation-token")
    expect(field).to_be_visible()
    expect(field).to_have_attribute("type", "password")
    expect(field).to_have_attribute("required", "")
    if wrong:
        field.fill(wrong)
        with page.expect_response("**/api/managed/exchange") as attempt:
            page.click("#activation-submit")
        assert attempt.value.status == 403
        expect(field).to_have_value("")
        expect(page.locator("#email-hint")).to_contain_text("does not match")
    field.fill(personal)
    with page.expect_request("**/api/managed/exchange") as retry:
        field.press("Enter")
    assert retry.value.headers["authorization"] == "Bearer " + personal
    assert retry.value.post_data_json == {"access_token":RAW}
    expect(field).to_have_count(0)
    stored = page.evaluate("JSON.stringify([localStorage,sessionStorage,location.href,document.cookie])")
    assert personal not in stored and RAW not in stored


def check(browser, lab, board, personal, wrong):
    page = browser.new_page(viewport={"width":375,"height":810})
    page.set_default_timeout(5000)
    errors, requests, revoked = [], [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def route(r):
        req = r.request
        url = urlsplit(req.url)
        path = url.path
        assert not url.query and not url.fragment
        requests.append(path)
        authorization = req.headers.get("authorization")
        if req.url.startswith(AUTH + "/"):
            assert req.headers.get("apikey") == PUBLISHABLE
            assert not authorization and req.method == "POST"
            assert not req.headers.get("referer")
            headers = {"Access-Control-Allow-Origin": lab}
            if path == "/auth/v1/otp":
                assert req.post_data_json == {"email": ADDRESS, "create_user": False}
                return r.fulfill(json={}, headers=headers)
            assert path == "/auth/v1/verify"
            data = req.post_data_json
            assert data == dict(email=ADDRESS, type="email", token=data["token"])
            if data["token"] != OTP:
                return r.fulfill(status=403, json={"message":"PRIVATE error"}, headers=headers)
            return r.fulfill(json=dict(access_token=RAW, refresh_token=REFRESH), headers=headers)
        assert req.url.startswith(lab + "/")
        if path == "/api/managed/exchange":
            assert req.post_data_json == {"access_token":RAW}
            assert authorization in (None,"Bearer "+personal,"Bearer "+wrong)
        if path in ("/api/managed/logout","/api/dashboard/login","/api/problems"):
            assert authorization.startswith("Bearer ros_studio_")
        if path in ("/api/dashboard","/api/dashboard/logout"):
            assert not board and authorization.startswith("Bearer ros_view_")
        if path.endswith("/logout"):
            assert req.post_data_json == {}
            revoked.append(authorization)
        return r.continue_()

    page.route("**/*", route)
    page.goto(lab + ("/problems.html" if board else "/dashboard.html"))
    expect(page.locator("#email-login")).to_be_visible()
    expect(page.locator("#token")).to_be_visible()
    assert "/auth/v1/otp" not in requests
    page.fill("#lab-email",ADDRESS)
    page.click("#email-submit")
    expect(page.locator("#lab-otp")).to_be_visible()
    page.fill("#lab-otp", "123456")
    page.click("#email-submit")
    expect(page.locator("#email-hint")).to_contain_text("Could not verify")
    assert "PRIVATE" not in page.locator("body").inner_text()
    assert "/api/managed/exchange" not in requests
    expect(page.locator("#lab-otp")).to_have_value("")
    page.click("#email-change")
    expect(page.locator("#lab-email")).to_be_editable()
    page.click("#email-submit")
    expect(page.locator("#lab-otp")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.fill("#lab-otp",OTP)
    page.click("#email-submit")
    if not board:
        # Cancel the first binding and prove neither credential remains in the UI.
        page.fill("#activation-token",personal)
        page.click("#activation-cancel")
        expect(page.locator("#activation-token")).to_have_count(0)
        expect(page.locator("#lab-email")).to_have_value("")
        expect(page.locator("#token")).to_be_visible()
        assert not revoked and "/api/dashboard/login" not in requests
        page.fill("#lab-email",ADDRESS)
        page.click("#email-submit")
        page.fill("#lab-otp",OTP)
        page.click("#email-submit")
        activate(page, personal, wrong)
    expect(page.locator("#identity")).to_have_text("Invited member")
    expect(page.locator("#welcome")).not_to_be_visible()
    expect(page.locator("#lab-email")).to_have_value("")
    expect(page.locator("#lab-otp")).to_have_value("")
    stored = page.evaluate("JSON.stringify([localStorage,sessionStorage,location.href,document.cookie])")
    assert all(value not in stored for value in (ADDRESS, RAW, REFRESH, OTP, "ros_studio_"))
    if board:
        assert not revoked and "ros_view_" not in stored
    else:
        assert len(revoked) == 1 and "ros_view_" in stored
        page.reload()
        expect(page.locator("#identity")).to_have_text("Invited member")
    with page.expect_response(lambda res: res.url.endswith("/logout")) as logout:
        page.click("#logout")
    assert logout.value.ok
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#identity")).to_have_text("")
    assert len(revoked) == (1 if board else 2)
    for credential in revoked:
        endpoint = "/api/problems" if "ros_studio_" in credential else "/api/dashboard"
        assert page.request.get(lab + endpoint,headers={"Authorization":credential}).status == 401
    assert "ros_view_" not in page.evaluate("JSON.stringify(sessionStorage)")
    assert not errors, errors
    page.close()


def check_magic(browser, lab, board, personal):
    context = browser.new_context()
    errors, verifiers, challenges = [], [], []
    destination = lab + ("/problems.html" if board else "/dashboard.html")
    auth_code = secrets.token_urlsafe(25)
    def prepare(page):
        page.set_default_timeout(6000)
        page.on("pageerror",lambda e: errors.append(str(e)))

    def supabase(r):
        req = r.request
        url = urlsplit(req.url)
        assert req.method == "POST" and req.headers["apikey"] == PUBLISHABLE
        assert not req.headers.get("referer") and not req.headers.get("authorization")
        body = req.post_data_json
        headers = {"Access-Control-Allow-Origin":lab}
        if url.path == "/auth/v1/otp":
            assert parse_qs(url.query) == {"redirect_to":[destination]}
            challenge = body.pop("code_challenge")
            assert body == dict(email=ADDRESS,create_user=False,code_challenge_method="s256")
            assert challenge not in challenges
            challenges.append(challenge)
            return r.fulfill(json={},headers=headers)
        assert url.path == "/auth/v1/token" and url.query == "grant_type=pkce"
        assert body["auth_code"] == auth_code
        verifier = body["code_verifier"]
        assert verifier not in verifiers
        verifiers.append(verifier)
        assert urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=") == challenges[-1]
        return r.fulfill(json={"access_token":RAW,"refresh_token":REFRESH}, headers=headers)

    context.route(AUTH + "/**",supabase)
    context.on("page",prepare)
    page = context.new_page()
    page.goto(destination)
    expect(page.locator("#email-submit")).to_contain_text("sign-in link")
    page.fill("#lab-email", ADDRESS)
    page.click("#email-submit")
    expect(page.locator("#email-hint")).to_contain_text("Keep this tab open")
    expect(page.locator("#lab-otp")).not_to_be_visible()
    assert ADDRESS not in page.evaluate("JSON.stringify([sessionStorage,localStorage])")
    # A different surface cannot authorize this one, even in the same browser.
    wrong = context.new_page()
    wrong.goto(lab + ("/dashboard.html" if board else "/problems.html") + "?code=" + auth_code)
    expect(wrong.locator("#email-hint")).to_contain_text("Connecting")
    assert auth_code not in wrong.url
    assert not verifiers
    wrong.close()
    if board:
        receiver = context.new_page()
        receiver.goto(destination + "?code=" + auth_code)
        expect(receiver.locator("#email-hint")).to_contain_text("Return to your original")
        expect(receiver.locator("#activation-token")).to_have_count(0)
        activate(page, personal)
        expect(receiver.locator("#email-hint")).to_contain_text("Signed in.")
        assert receiver.url == destination
        assert receiver.evaluate("JSON.stringify([sessionStorage,localStorage])") == "[{},{}]"
    else:
        page.goto(destination + "?code=" + auth_code)
    expect(page.locator("#identity")).to_have_text("Invited member")
    assert page.url == destination
    assert len(verifiers) == 1
    stored = page.evaluate("JSON.stringify([localStorage,sessionStorage,location.href,document.cookie])")
    assert all(value not in stored for value in (ADDRESS, RAW, REFRESH, auth_code, verifiers[0], "ros_studio_"))
    with page.expect_response(lambda res: res.url.endswith("/logout")):
        page.click("#logout")
    expect(page.locator("#welcome")).to_be_visible()
    page.goto("about:blank")
    page.goto(destination+"#error=access_denied&error_description=private")
    expect(page.locator("#email-hint")).to_contain_text("expired")
    assert page.url == destination
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    subject = str(uuid4())

    def user(settings, access_token):
        assert settings == (AUTH, PUBLISHABLE) and access_token == RAW
        return dict(id=subject,role="authenticated",email=ADDRESS,email_confirmed_at="2020-01-01T00:00:00+00:00")

    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw, \
            patch.dict(os.environ,RESEARCH_OS_SUPABASE_URL=AUTH,RESEARCH_OS_SUPABASE_KEY=PUBLISHABLE,RESEARCH_OS_MAGIC_LINK="0"), \
            patch.object(managed_auth,"_user",user):
        db = folder + "/lab.db"
        personal = issue(db,"lab","Invited member","researcher")
        with sqlite3.connect(db) as conn:
            member = conn.execute("SELECT id FROM credentials").fetchone()[0]
        conn.close()
        wrong = issue(db,"lab","Other member","researcher")
        managed_auth.enroll(db,member,ADDRESS)
        with make_server(0,db,True) as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                for board in (False,True):
                    check(browser, f"http://127.0.0.1:{srv.server_port}", board, personal, wrong)
                with patch.dict(os.environ,RESEARCH_OS_MAGIC_LINK="1"):
                    for board in (False,True):
                        if board:
                            with sqlite3.connect(db) as conn:
                                conn.execute("DELETE FROM managed_activation WHERE member=?", (member,))
                            conn.close()
                        check_magic(browser, f"http://127.0.0.1:{srv.server_port}", board, personal)
            finally:
                browser.close()
                srv.shutdown()
    print("Simulated OTP and PKCE email links, live lab session exchange, retry and revocation passed on both surfaces.")
