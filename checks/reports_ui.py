"""Read a completed loop on a real shared board with deterministic test receipts."""

import hashlib
import json
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

from lab_access import issue
from sandbox_run import IMAGE
from server import make_server, tasks


def exercise(db, origin, browser):
    user = issue(db, "pilot", "Professor", "lead")

    def post(path, token=user, **body):
        return tasks(db, "/api/sessions" + path, body, "Bearer " + token, True)

    sid = post("", title="A threshold experiment", model="demo", harness="codex")["id"]
    path = f"/{sid}/"
    token = post(path + "key")["token"]

    def agent(action, **data):
        return post(path + action, token, **data)

    post(path + "file", name="private.txt", content="EXCLUDED_SECRET")
    post(
        path + "loop-start",
        goal="Locate the first integer above the threshold",
        criteria="Compare adjacent integers",
        files=[],
        max_runs=1,
        max_calls=2,
        max_seconds=240,
    )
    job = agent("poll", autonomy=True)["job"]
    agent(
        "finish",
        lease=job["lease"],
        done=True,
        files=[],
        text=json.dumps(
            {
                "action": "run",
                "summary": "Check consecutive sums",
                "script": "print(1015)",
            }
        ),
    )
    run = agent("experiment-poll", autonomy=True)["job"]
    content = "n,sum\n13,819\n14,1015\n"
    checksum = hashlib.sha256(content.encode()).hexdigest()
    agent(
        "experiment-finish",
        lease=run["lease"],
        result={
            "image_digest": IMAGE,
            "image_id": "sha256:" + "b" * 64,
            "platform": "linux/amd64",
            "exit_code": 0,
            "duration_ms": 93,
            "stdout": "13: 819\n14: 1015",
            "stderr": "",
            "files": [{"name": "boundary.csv", "content": content, "sha256": checksum}],
        },
    )
    report = "The first crossing is **14**.\n\n## Evidence\n\n$14^2$ raises the sum to 1015.\n\n## Limitations\n\nInteger inputs only.\n\n<img src=x onerror=alert(1)> ![x](https://example.invalid/query)"
    turn = agent("poll", autonomy=True)["job"]
    agent(
        "finish",
        lease=turn["lease"],
        done=True,
        files=[],
        text=json.dumps({"action": "finish", "summary": report}),
    )
    errors = []
    pg = browser.new_page(viewport={"width": 375, "height": 840})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.set_default_timeout(5000)
    pg.goto(origin + "/?view=sessions")
    pg.fill("#token", user)
    pg.click("#login button")

    def click(name):
        pg.get_by_role("button", name=name, exact=True).click()

    article = pg.get_by_role("article", name="Research report")
    expect(article).to_be_visible()
    expect(article.locator(".report-lead")).to_contain_text("first crossing is 14")
    expect(article.locator("math:visible")).to_have_count(1)
    expect(article.locator("img")).to_have_count(0)
    expect(article).to_contain_text("Integer inputs only")
    expect(article).to_contain_text("boundary.csv")
    expect(article.locator(".report-table meter")).to_have_count(2)
    expect(article.locator(".report-table meter").last).to_have_attribute("value", "1015")
    expect(pg.locator(".rs-thread")).to_be_hidden()
    for width in [375, 1280]:
        pg.set_viewport_size({"width": width, "height": 840})
        assert pg.evaluate(
            "[document.documentElement,document.querySelector('.report-content')].every(e=>e.scrollWidth<=e.clientWidth)"
        )
    pg.get_by_text("Full agent response", exact=True).click()
    expect(article.locator("details[open]")).to_contain_text("Integer inputs only")
    click("Conversation")
    expect(pg.locator(".rs-thread")).to_be_visible()
    pg.evaluate("refresh(true)")
    expect(pg.locator(".rs-thread")).to_be_visible()
    click("Report")
    with pg.expect_download() as dl:
        click("Download Markdown")
    text = dl.value.path().read_text()
    assert dl.value.suggested_filename.endswith(".md") and checksum in text
    assert "EXCLUDED_SECRET" not in text and report in text
    click("Open run #" + str(run["id"]))
    expect(pg.locator(".exp-dialog")).to_contain_text("boundary.csv")
    assert (
        pg.evaluate(
            'reportParts("Goal: Find the integer. Answer: The first crossing is 14. Limitations: Integer inputs only.").answer'
        )
        == "The first crossing is 14."
    )
    click("Close")
    pg.get_by_label("Message your agent").fill("Explain the second row.")
    click("Send")
    expect(pg.locator(".rs-thread")).to_be_visible()
    expect(pg.locator(".rs-thread")).to_contain_text("Explain the second row.")
    followup = agent("poll")["job"]
    agent(
        "finish",
        lease=followup["lease"],
        done=True,
        files=[],
        text="The second row gives 1015.",
    )
    pg.evaluate("refresh(true)")
    expect(pg.locator(".rs-thread")).to_contain_text("The second row gives 1015.")
    click("Report")
    expect(article).to_be_visible()
    assert not errors, errors
    print(
        "Report, conversation, math, export, private inputs, legacy answer and receipt navigation passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        db = tmp + "/reports.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = p.chromium.launch(channel="chrome")
            try:
                exercise(db, f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
