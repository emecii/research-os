import os, sys, subprocess, tempfile, threading
from server import make_server
from lab_access import issue
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
    db = d + "/lab.db"
    with make_server(0, db, True) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        lead = issue(db, "alpha", "Jane", "lead", 1)
        worker = issue(db, "alpha", "CPU", "worker", 1)
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.set_default_timeout(15000)
        errors = []
        pg.on("pageerror", errors.append)
        pg.goto("http://127.0.0.1:" + str(srv.server_port) + "/?view=objectives")
        pg.fill("#token", lead)
        pg.click("#login button")
        pg.click('button:has-text("Try a sample objective")')
        pg.click("#objective-form .primary")
        pg.wait_for_selector("#objective-detail")
        for name, stages in [("Analyst", "plan,execute"), ("Verifier", "verify")]:
            token = issue(db, "alpha", name, "worker", 1)
            subprocess.run(
                [
                    sys.executable,
                    "node.py",
                    "--url",
                    f"http://127.0.0.1:{srv.server_port}",
                    "--name",
                    name,
                    "--stages",
                    stages,
                ],
                check=True,
                timeout=25,
                env={**os.environ, "RESEARCH_OS_TOKEN": token},
            )
        pg.wait_for_selector('.verdict:has-text("Supported")')
        with pg.expect_download() as download:
            pg.click('button:has-text("Download report")')
        report = download.value.path().read_text()
        assert (
            "Direction changed" in report
            and "Analyst" in report
            and "Verifier" in report
        )
        pg.click("#new-objective")
        pg.fill("#objective-form [name=objective]", "Sample literature request")
        pg.select_option("#objective-mode", "external")
        pg.fill("#objective-form [name=model]", "model-x")
        pg.click("#literature-options summary")
        pg.fill("[name=literature_query]", "Public topic")
        pg.fill("[name=timeout]", "10")
        pg.click("#objective-form .primary")
        pg.wait_for_selector('#objective-form .error:has-text("30 seconds")')
        pg.fill("[name=timeout]", "45")
        pg.click("#objective-form .primary")
        pg.wait_for_selector('#objective-detail h2:has-text("Sample literature")')
        pg.click('button:has-text("Stop objective")')
        pg.click("#stop-form .danger")
        pg.wait_for_selector('#objective-detail .badge:has-text("Stopped")')
        pg.click("#logout")
        pg.fill("#token", worker)
        pg.click("#login button")
        pg.wait_for_selector("#objective-detail")
        assert not pg.is_visible("#new-objective")
        pg.click('nav button:has-text("Worker network")')
        assert not pg.is_visible('button:has-text("Edit limits")')
        assert not errors, errors
        b.close()
        srv.shutdown()
        print(
            "Shared mode, external model, Crossref validation, stopping and role controls passed"
        )
