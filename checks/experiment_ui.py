"""Browser coverage for opt-in desktop setup, run history, reproducibility and import.

Set RESEARCH_OS_TEST_DOCKER=1 to execute the example with the downloaded agent.
Default CI injects a synthetic receipt through the actual lease API.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from experiments import sha
from lab_access import issue
from sandbox_run import IMAGE
from server import make_server, tasks


def exercise(db, origin, browser, root):
    user = issue(db, "pilot", "Professor", "lead")
    errors = []
    pg = browser.new_page(viewport={"width": 375, "height": 820})
    pg.set_default_timeout(8000)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(origin + "/?view=sessions")
    pg.fill("#token", user)
    pg.click("#login button")

    def press(label):
        pg.get_by_role("button", name=label, exact=True).click()

    def fits():
        assert pg.evaluate(
            "[document.documentElement,...document.querySelectorAll('dialog[open]')]"
            ".every(e => e.scrollWidth <= e.clientWidth)"
        )

    press("New research")
    pg.fill(".rs-dialog [name=title]", "Layers")
    press("Start research")
    press("Add file")
    pg.fill(".rs-dialog [name=name]", "context.txt")
    pg.fill(".rs-dialog [name=content]", "Selected input")
    press("Save file")
    press("Set up experiments")
    command = pg.locator(".session-pair .stack > code")
    expect(command).to_contain_text("--allow-experiments")
    expect(command).not_to_contain_text("--companion")
    pg.get_by_label("Connection mode").select_option("companion")
    expect(command).to_contain_text("--companion install")
    expect(pg.locator(".session-pair")).to_contain_text("docker pull " + IMAGE)
    press("Generate companion key")
    field = pg.get_by_label("Private runner key")
    expect(field).to_be_visible()
    key = field.input_value()
    assert key and key not in command.inner_text()
    fits()
    with pg.expect_download() as dl:
        pg.get_by_role("link", name="Download agent.pyz", exact=True).click()
    runner = root / "agent.pyz"
    dl.value.save_as(runner)
    press("Done")

    def run():
        if os.getenv("RESEARCH_OS_TEST_DOCKER") == "1":
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(runner),
                    "--url",
                    origin,
                    "--session",
                    "1",
                    "--harness",
                    "codex",
                    "--model",
                    "gpt-6.3-astra",
                    "--allow-external",
                    "--allow-experiments",
                    "--limit",
                    "1",
                ],
                check=True,
                timeout=60,
                cwd=root,
                env={**os.environ, "RESEARCH_OS_TOKEN": key},
            )
        else:

            def call(name, data):
                return tasks(
                    db,
                    "/api/sessions/1/experiment-" + name,
                    data,
                    authorization="Bearer " + key,
                    shared=True,
                )

            job = call("poll", {})["job"]
            content = "n,sum,square\n100,10000,10000"
            call(
                "finish",
                dict(
                    lease=job["lease"],
                    result=dict(
                        image_digest=IMAGE,
                        image_id="sha256:" + "1" * 64,
                        platform="linux/amd64",
                        duration_ms=12,
                        exit_code=0,
                        stdout="Verified the first 100 squares.",
                        stderr="",
                        files=[
                            dict(
                                name="squares.csv", content=content, sha256=sha(content)
                            )
                        ],
                    ),
                ),
            )
        pg.evaluate("refresh(true)")

    press("New run")
    pg.get_by_label("Load script").select_option("example")
    pg.get_by_label("context.txt").check()
    fits()
    press("Queue experiment")
    expect(pg.locator(".exp-card")).to_contain_text("Run #1 · Queued")
    run()
    pg.get_by_text("Run #1 · Completed").click()
    dialog = pg.locator(".exp-dialog[open]")
    expect(dialog).to_contain_text("Verified the first 100 squares.")
    pg.get_by_text("squares.csv", exact=True).click()
    expect(dialog).to_contain_text("100,10000,10000")
    fits()
    with pg.expect_download() as dl:
        press("Download run record")
    receipt = json.loads(dl.value.path().read_text())
    assert receipt["inputs"] == [{"name": "context.txt", "content": "Selected input"}]
    artifact = receipt["result"]["files"][0]
    assert sha(artifact["content"]) == artifact["sha256"]
    press("Reproduce run")
    expect(pg.locator(".exp-card")).to_contain_text("Run #2 · Queued")
    run()
    pg.set_viewport_size({"width": 1280, "height": 870})
    pg.get_by_text("Run #2 · Completed").click()
    expect(dialog).to_contain_text("Results match the original run.")
    fits()
    press("Add to workspace")
    for name in ["run-2.json", "run-2.py", "run-2-squares.csv"]:
        expect(pg.locator(".rs-side")).to_contain_text(name)
    pg.reload()
    pg.get_by_text("Run #1 · Completed").click()
    press("Reproduce run")
    pg.get_by_text("Run #3 · Queued").click()
    press("Cancel run")
    expect(pg.locator(".exp-card")).to_contain_text("Run #3 · Cancelled")
    fits()
    assert not errors, errors
    print(
        "Companion setup, experiment, capture, replay, import and cancellation passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        db = tmp + "/experiments.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel="chrome")
            try:
                exercise(db, f"http://127.0.0.1:{srv.server_port}", browser, Path(tmp))
            finally:
                browser.close()
                srv.shutdown()
