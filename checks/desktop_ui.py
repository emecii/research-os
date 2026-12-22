"""Exercise the browser half of the Mac bridge with a real local session API.
Set ROS_DESKTOP_LIVE=1 on a Mac to use both CLIs from the built app.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from server import make_server, tasks


def exercise(page, db, url, member):
    live = os.getenv("ROS_DESKTOP_LIVE") == "1"
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    children = {}
    started = []
    denied = []

    def stop(sid):
        proc = children.pop(sid, None)
        if proc:
            proc.terminate()
            proc.wait(timeout=12)

    def bridge(data):
        action = data.pop("action")
        if action == "start":
            sid = data["session"]
            assert data["token"].startswith("ros_agent_") and data["token"] != member
            assert not data["experiments"] and not data["autonomy"]
            if len(started) == 2:
                denied.append(data["token"])
                raise RuntimeError("User declined")
            started.append(data["harness"])
            if live:
                runner = Path(
                    ".runs/Research OS.app/Contents/Resources/runner/desktop_runner.py"
                ).resolve()
                assert runner.exists()
                proc = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-u", str(runner)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                )
                children[sid] = proc
                proc.stdin.write((json.dumps(dict(data, url=url)) + "\n").encode())
                proc.stdin.close()
            else:
                path = f"/api/sessions/{sid}/"

                def worker(route, body):
                    return tasks(
                        db, path + route, body, "Bearer " + data["token"], True
                    )

                job = worker("poll", {})["job"]
                worker(
                    "finish", dict(lease=job["lease"], text="408", files=[], done=True)
                )
        elif action == "stopAll":
            for sid in list(children):
                stop(sid)
        else:
            assert action == "status"
        return dict(
            sessions=list(children), python=True, codex=True, claude=True, docker=True
        )

    page.expose_function("nativeTest", bridge)
    page.add_init_script(
        "window.webkit={messageHandlers:{researchOS:{postMessage:data=>nativeTest(data)}}}"
    )
    page.set_default_timeout(6000)

    def press(title):
        page.get_by_role("button", name=title, exact=True).click()

    try:
        page.goto(url + "/?view=sessions")
        page.fill("#token", member)
        page.click("#login button")
        for i, h in enumerate(["codex", "claude", "codex"]):
            press("New research")
            page.fill(".rs-dialog[open] [name=title]", f"Local test {i}")
            page.select_option(".rs-dialog[open] [name=harness]", h)
            page.fill(
                ".rs-dialog[open] [name=prompt]",
                "What is 17 times 24? Only reply with the integer.",
            )
            expect(page.get_by_label("Start on this Mac")).to_be_checked()
            press("Start research")
            if i < 2:
                expect(page.locator(".rs-thread")).to_contain_text(
                    "408", timeout=90000 if live else 6000
                )
                print(h, "reply received", flush=True)
            else:
                expect(page.locator("#toast")).to_contain_text("cancelled")
                assert denied
                assert not any(denied[0] in s for s in [page.content(), page.url])
                from lab_access import Problem

                try:
                    tasks(db, "/api/session", None, "Bearer " + denied[0], True)
                except Problem as exc:
                    assert exc.status == 401
                else:
                    raise AssertionError("Cancelled credential remained valid")
        assert started == ["codex", "claude"] and not errors
        page.click("#logout")
        expect(page.locator("#login")).to_be_visible(timeout=20000)
        assert not children
        print("Start, cancellation, credential revocation and logout passed.")
    finally:
        for sid in list(children):
            stop(sid)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        db = Path(folder) / "test.db"
        member = issue(db, "demo", "Professor", "lead")
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel="chrome")
            try:
                exercise(
                    browser.new_page(),
                    db,
                    f"http://127.0.0.1:{srv.server_port}",
                    member,
                )
            finally:
                browser.close()
                srv.shutdown()
