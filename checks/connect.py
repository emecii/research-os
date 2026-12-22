"""Real pairing and model selection without provider traffic."""

import shlex, tempfile, threading, zipfile
from playwright.sync_api import sync_playwright, expect
from server import make_server, tasks
from lab_access import issue

with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
    db = d + "/lab.db"
    with make_server(0, db, True) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        lead = issue(db, "pilot", "Professor", "lead", 1)
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1280, "height": 840})
        pg.set_default_timeout(10000)
        errors = []
        pg.on("pageerror", errors.append)
        pg.on("dialog", lambda d: d.accept())
        pg.goto(base + "/?view=workers")
        pg.fill("#token", lead)
        pg.click("#login button")

        def press(label):
            pg.get_by_role("button", name=label, exact=True).first.click()

        press("Connect agent")
        with pg.expect_download() as download:
            pg.click("#agent-dialog a")
        with zipfile.ZipFile(download.value.path()) as package:
            assert "__main__.py" in package.namelist()
        pg.fill("#agent-form [name=model]", "x;echo hello")
        assert pg.is_disabled("#agent-issue")
        pg.select_option("#agent-form [name=harness]", "custom")
        path = "/opt/agent's file; echo"
        pg.fill("#agent-form [name=executable]", path)
        pg.fill("#agent-form [name=model]", "lab-test")
        command = shlex.split(pg.locator("#agent-dialog code").last.inner_text())
        assert command[command.index("--executable") + 1] == path
        assert "--allow-external" in command and "--prompt-token" in command
        assert base in command and lead not in command
        press("Generate 2-hour token")
        pg.wait_for_selector("#agent-secret input")
        press("Revoke token")
        pg.wait_for_selector("#agent-secret input", state="hidden")
        for harness, model, role in [
            ("codex", "lab-analyst", "plan,execute"),
            ("claude", "lab-review", "verify"),
        ]:
            pg.select_option("#agent-form [name=harness]", harness)
            pg.select_option("#agent-form [name=role]", role)
            pg.fill("#agent-form [name=model]", model)
            press("Generate 2-hour token")
            pg.wait_for_selector("#agent-secret input")
            key = pg.input_value("#agent-secret input")
            assert key.startswith("ros_") and key not in pg.inner_text(
                "#agent-commands"
            )
            tasks(
                db,
                "/api/workers/register",
                dict(
                    name=pg.input_value("#agent-form [name=agent_name]"),
                    model=model,
                    harness=harness,
                    stages=role.split(","),
                    parallel_capable=True,
                ),
                authorization="Bearer " + key,
                shared=True,
            )
            if role == "verify":
                pg.wait_for_selector(
                    '#agent-presence:has-text("Matching agent connected")'
                )
            press("Done")
            expect(pg.locator("#agent-secret input")).to_have_value("")
            if role != "verify":
                pg.set_viewport_size({"width": 375, "height": 812})
                press("Connect agent")
                assert pg.evaluate(
                    "document.querySelector('#agent-dialog').scrollWidth<=document.querySelector('#agent-dialog').clientWidth"
                )
        pg.goto(base + "/?view=objectives")
        pg.click("#new-objective")
        pg.select_option("#objective-mode", "external")
        press("lab-analyst")
        assert "Waiting for an independent" in pg.inner_text("#model-availability")
        press("lab-review")
        assert "Connected agents" in pg.inner_text("#model-availability")
        assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors, errors
        b.close()
        srv.shutdown()
        print(
            "Agent download, commands, scoped key pairing, revocation and mobile model picker passed."
        )
