import json, threading, tempfile
from server import make_server
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
    with make_server(0, d + "/test.db") as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 375, "height": 812})
        pg.set_default_timeout(5000)
        pg.goto(f"http://127.0.0.1:{srv.server_port}/?view=store")
        pg.locator(".hs-open").first.click()
        with pg.expect_download() as download:
            pg.get_by_role("button", name="Export JSON").click()
        recipe = json.loads(download.value.path().read_bytes())
        assert (
            recipe["cpu_cores"] == 1
            and recipe["memory_mib"] == 256
            and recipe["entry_point"] == "research-os.objective.v1"
            and "status" not in recipe
        )
        pg.keyboard.press("Escape")

        def upload(data):
            pg.locator(".hs-root input[type=file]").set_input_files(
                dict(
                    name="recipe.json",
                    mimeType="application/json",
                    buffer=json.dumps(data).encode(),
                )
            )

        upload(dict(recipe, command="echo hello"))
        pg.wait_for_selector('#toast:has-text("Invalid manifest")')
        assert pg.locator(".hs-publisher").count() == 0
        upload(
            dict(
                recipe,
                license="Internal",
                cpu_cores=2,
                memory_mib=768,
                slug="imported-test",
            )
        )
        pg.wait_for_selector(".hs-publisher")
        assert pg.input_value(".hs-publisher [name=slug]") == "imported-test"
        assert pg.input_value(".hs-publisher [name=license]") == "Internal"
        assert pg.locator(".hs-card").count() == 3
        pg.click(".hs-publisher .primary")
        pg.wait_for_selector(".hs-success")
        assert "768 MiB" in pg.locator(".hs-dialog[open]").inner_text()
        assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth")
        print("Manifest export, rejection, draft-only import and publication passed.")
        b.close()
        srv.shutdown()
