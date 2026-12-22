"""Check worker history across heartbeat refreshes, including the all-offline state."""

import sqlite3
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from server import make_server, tasks

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    db = folder + "/board.db"
    with make_server(0, db) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def register(name):
            return tasks(
                db,
                "/api/workers/register",
                dict(name=name, model="cpu", harness="cpu", stages=["plan", "execute"]),
            )

        def expire():
            with sqlite3.connect(db) as conn:
                conn.execute("UPDATE fleet_workers SET last_seen=last_seen-120")

        register("Earlier")
        register("Analyst")
        expire()
        live = register("Analyst")
        objective = tasks(db, "/api/objectives", dict(objective="Compare two samples"))
        tasks(db, "/api/workers/poll", live)
        register("Ready")
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(f"http://127.0.0.1:{srv.server_port}/?view=workers")
        history = page.locator('details[data-key="offline-sessions"]')
        summary = history.locator("summary")
        expect(summary).to_have_text("Offline sessions (2)")
        expect(page.locator(".worker-entry:visible .badge")).to_have_text(
            ["Busy", "Online"]
        )
        expect(page.locator(".fleet-stats strong").first).to_have_text("2")
        summary.click()
        expect(history.locator(".worker-name strong")).to_have_text(
            ["Analyst", "Earlier"]
        )
        register("Another")
        page.evaluate("refresh()")
        expect(history.locator(".worker-entry").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        summary.click()
        tasks(db, f"/api/objectives/{objective['id']}/cancel", {})
        expire()
        page.evaluate("refresh()")
        expect(summary).to_have_text("Offline sessions (5)")
        expect(page.get_by_text("No agents connected.", exact=False)).to_be_visible()
        expect(page.locator(".worker-entry:visible")).to_have_count(0)
        page.set_viewport_size({"width": 1280, "height": 900})
        register("Back online")
        page.evaluate("refresh()")
        expect(page.locator(".worker-entry:visible .worker-name strong")).to_have_text(
            ["Back online"]
        )
        summary.click()
        expect(history.locator(".worker-entry")).to_have_count(5)
        page.reload()
        expect(summary).to_be_visible()
        expect(history.locator(".worker-entry").first).to_be_hidden()
        browser.close()
        srv.shutdown()
        print("Worker ordering, collapsed history, refresh and reconnection passed.")
