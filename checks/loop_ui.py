"""Drive a real board in Chrome with deterministic planner and sandbox responses."""

import json
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from sandbox_run import IMAGE
from server import make_server, tasks


def exercise(db, origin, browser):
    user = issue(db, "pilot", "Professor", "lead")
    errors = []
    pg = browser.new_page(viewport={"width": 375, "height": 830})
    pg.set_default_timeout(5500)
    pg.on("pageerror", lambda error: errors.append(str(error)))

    def post(action, payload, token=user):
        return tasks(db, "/api/sessions" + action, payload, "Bearer " + token, True)

    def press(name):
        pg.get_by_role("button", name=name, exact=True).click()

    def fits():
        assert pg.evaluate(
            "[document.documentElement,...document.querySelectorAll('dialog[open]')]"
            ".every(e => e.scrollWidth <= e.clientWidth)"
        )

    session = post("", dict(title="Adaptive test", harness="codex", model="demo"))
    path = f"/{session['id']}/"
    post(path + "file", dict(name="sample.csv", content="A,42"))
    post(path + "file", dict(name="private.txt", content="PRIVATE_CANARY"))
    pg.goto(origin + "/?view=sessions")
    pg.fill("#token", user)
    pg.click("#login button")
    press("Connect agent")
    command = pg.locator(".session-pair .stack > code")
    auto = pg.get_by_label("Allow autonomous experiments", exact=False)
    docker = pg.get_by_label("Enable isolated Python experiments", exact=False)
    expect(auto).to_be_disabled()
    docker.check()
    expect(command).not_to_contain_text("--allow-autonomy")
    auto.check()
    pg.get_by_label("Connection mode").select_option("companion")
    expect(command).to_contain_text("--companion install")
    expect(command).to_contain_text("--allow-experiments --allow-autonomy")
    docker.uncheck()
    expect(auto).not_to_be_checked()
    expect(command).not_to_contain_text("--allow-autonomy")
    fits()
    press("Done")
    key = post(path + "key", {})["token"]

    def runner(action, **payload):
        return post(path + action, payload, key)

    def start():
        press("Plan experiments")
        press("Use example")
        pg.get_by_label("sample.csv", exact=True).check()
        consent = pg.locator(".loop-consent input")
        consent.check()
        pg.locator(".loop-plan [name=max_calls]").fill("2")
        expect(consent).not_to_be_checked()
        pg.locator(".loop-plan [name=max_runs]").fill("1")
        fits()
        consent.check()
        press("Approve and start")
        expect(pg.locator(".loop-panel")).to_contain_text("0 / 2 calls")

    start()
    expect(pg.locator(".loop-panel")).to_contain_text("Waiting for agent")
    press("Stop loop")
    expect(pg.locator(".loop-panel")).to_contain_text("Stopped")
    start()
    assert runner("poll")["job"] is None
    job = runner("poll", autonomy=True)["job"]
    assert "PRIVATE_CANARY" not in job["prompt"] and "A,42" in job["prompt"]
    runner(
        "finish",
        lease=job["lease"],
        files=[],
        done=True,
        text=json.dumps(
            dict(action="run", summary="Test midpoint error", script="print(42)")
        ),
    )
    pg.evaluate("refresh(true)")
    expect(pg.locator(".loop-panel")).to_contain_text("1 / 1 runs")
    expect(pg.get_by_role("button", name="New run", exact=True)).to_be_disabled()
    fits()
    execution = runner("experiment-poll", autonomy=True)["job"]
    runner(
        "experiment-finish",
        lease=execution["lease"],
        result=dict(
            image_digest=IMAGE,
            image_id="sha256:" + "a" * 64,
            platform="linux/amd64",
            exit_code=0,
            duration_ms=100,
            stdout="CANARY_42",
            stderr="",
            files=[],
        ),
    )
    job = runner("poll", autonomy=True)["job"]
    assert "CANARY_42" in job["prompt"]
    runner(
        "finish",
        lease=job["lease"],
        files=[],
        done=True,
        text=json.dumps(
            dict(action="finish", summary="Final analysis of the measured value")
        ),
    )
    pg.reload()
    expect(pg.locator(".loop-panel")).to_contain_text("2 / 2 calls")
    expect(pg.locator(".rs-thread")).to_contain_text("Final analysis")
    press("View history")
    expect(pg.locator(".loop-log")).to_contain_text("Agent report")
    fits()
    pg.get_by_label("Approved loops").select_option("1")
    expect(pg.locator(".loop-log")).to_contain_text("Stopped by the session owner")
    pg.set_viewport_size({"width": 1280, "height": 870})
    pg.get_by_label("Approved loops").select_option("2")
    with pg.expect_download() as dl:
        press("Download history")
    record = json.loads(dl.value.path().read_text())
    assert (
        record["id"] == 2
        and record["files"] == ["sample.csv"]
        and record["status"] == "completed"
    )
    press("View run #1")
    expect(pg.locator(".exp-dialog")).to_contain_text("CANARY_42")
    fits()
    assert not errors, errors
    print(
        "Approval, runner opt-in, stop, inspection, history and receipt links passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        db = tmp + "/loop.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel="chrome")
            try:
                exercise(db, f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
