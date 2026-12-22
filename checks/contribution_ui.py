"""Exercise the contribution controls and a real CPU workflow on a temporary board."""

import os
import subprocess
import sys
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
from server import make_server, tasks


with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    db = folder + "/lab.db"
    with make_server(0, db) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{srv.server_port}"
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 375, "height": 812})
        page.set_default_timeout(5000)
        page.goto(origin + "/?view=workers")

        def edit(mode, limit):
            page.get_by_role("button", name="Edit contribution").click()
            dialog = page.locator("#contribution-dialog")
            dialog.locator("select").select_option(mode)
            field = dialog.locator("input")
            field.fill(limit)
            page.evaluate("refresh()")
            expect(field).to_have_value(limit)
            dialog.get_by_role("button", name="Save changes").click()
            expect(dialog).to_have_count(0)

        def run(stages):
            subprocess.run(
                [sys.executable, "node.py", "--url", origin, "--name", "CPU",
                 "--stages", stages],
                check=True, timeout=20,
                env={k: v for k, v in os.environ.items() if not k.startswith("RESEARCH_OS_")},
            )

        tasks(db, "/api/objectives", dict(
            objective="Compare the average latency. Is it robust to outliers?",
            context="Baseline: 4,5,6\nCandidate: 1,2,20",
            max_steps=3, budget=5, model="cpu",
        ))
        edit("active", "1")
        run("plan,execute")
        run("plan,execute")
        page.reload()
        expect(page.locator(".worker-entry .badge")).to_have_text(["Capped", "Capped"])
        assert tasks(db, "/api/workers/usage")["started"] == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        edit("paused", "")
        run("execute")
        assert tasks(db, "/api/workers/usage")["started"] == 1
        page.reload()
        edit("active", "")
        run("execute")
        run("verify")
        assert tasks(db, "/api/objectives")[0]["status"] == "completed"
        usage = tasks(db, "/api/workers/usage")
        assert usage["succeeded"] == usage["started"] == 5
        page.set_viewport_size({"width": 1280, "height": 900})
        page.reload()
        page.locator('details[data-key="objective-usage"] summary').click()
        expect(page.locator(".usage-line").first).to_contain_text("5 submitted")
        browser.close()
        srv.shutdown()
        print("Cap, reconnect, pause, resume and independent CPU verification passed.")
