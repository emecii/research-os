"""Public bench report tests use fixtures only and never launch model calls."""

import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.suite_report import ARMS, PROBLEMS, render

STATIC = Path(__file__).resolve().parents[1] / "static"


def samples():
    return [
        {
            "arm": name,
            "problem": problem,
            "trial": 1,
            "status": "ok",
            "seconds": 103.2,
            "tokens": 12345 + i,
            "attempts": 1,
            "smape": 8.1 + i * 3,
            "mase": 0.89 + i * 0.1,
            "baseline_smape": 12.5,
            "baseline_mase": 1.1,
            "replay": True,
            "validation_smape": 7 + i,
            "issues": [],
            "model": "private test identifier",
        }
        for problem in PROBLEMS
        for i, name in enumerate(ARMS)
    ]


class PublicBench(unittest.TestCase):
    def test_no_private_arbitrary_strings_or_inline_styles(self):
        row = samples()[0]
        row.update(
            issues=["<script>PRIVATE</script>"],
            token="PRIVATE",
            error="PRIVATE",
            attempts="PRIVATE",
            model="PRIVATE",
            validation_smape=True,
        )
        html = render([row], web=True)
        self.assertNotIn("PRIVATE", html)
        self.assertNotIn("True", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("<style", html)
        self.assertNotIn("style=", html)
        self.assertIn("1 flag", html)
        self.assertIn('href="/bench.css"', html)
        for key in ("problem", "arm"):
            with self.assertRaises(ValueError):
                render([{**row, key: "PRIVATE"}])

    def test_failures_and_comparisons(self):
        rows = samples()
        rows[0].update(status="timeout", tokens=None, seconds=1777.9)
        rows[1].update(mase=1.11)
        rows[2].update(smape=12.5, mase=1.0)
        rows[3].update(replay=False)
        rows[4].update(smape=float("nan"))
        html = render(rows)
        self.assertIn("<style>", html)
        self.assertNotIn("/bench.css", html)
        self.assertNotIn("private test identifier", html)
        self.assertIn("1,777.9 s", html)
        self.assertNotIn("nan%", html)
        self.assertEqual(html.count('class="good"'), 1)
        self.assertEqual(html.count("Unscored"), 2)
        self.assertIn("Mismatch", html)
        self.assertIn("4 <small>/ 6", html)
        self.assertIn("<dt>Replayed</dt><dd>3", html)
        self.assertEqual(render([]).count("Pending"), 6)

    def test_conflicting_results(self):
        rows = samples()
        with self.assertRaises(ValueError):
            render(rows + [rows[0]])
        rows[0].update(baseline_smape=0.8)
        with self.assertRaises(ValueError):
            render(rows)

    @unittest.skipUnless(
        importlib.util.find_spec("starlette") and importlib.util.find_spec("httpx"),
        "gateway dependencies required",
    )
    def test_public_link_with_locked_gateway(self):
        from starlette.testclient import TestClient

        from gateway import application

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("server.STATIC", Path(tmp) / "static"),
        ):
            folder = Path(tmp) / "static"
            folder.mkdir()
            for name in ("dashboard.html", "bench.css"):
                shutil.copyfile(STATIC / name, folder / name)
            (folder / "bench.html").write_text(render(samples(), web=True))
            origin = "https://pilot.example"
            with TestClient(application(tmp + "/lab.db", origin), base_url=origin) as c:
                self.assertIn('href="/bench.html"', c.get("/dashboard.html").text)
                response = c.get("/bench.html")
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "default-src 'self'", response.headers["content-security-policy"]
                )
                self.assertIn('href="/dashboard.html"', response.text)
                self.assertIn("text/css", c.get("/bench.css").headers["content-type"])
                self.assertEqual(c.get("/api/tasks").status_code, 401)
                self.assertEqual(c.get("/results.json").status_code, 404)


@unittest.skipUnless(
    os.environ.get("BENCH_BROWSER_TEST") == "1",
    "opt in to local Chrome using BENCH_BROWSER_TEST=1",
)
class PortalNavigation(unittest.TestCase):
    def test_bench_from_dashboard(self):
        import threading

        from playwright.sync_api import sync_playwright

        from server import make_server

        rows = samples()
        rows[0]["issues"] = ["PRIVATE dummy message"]
        rows[-1].update(status="error", replay=False, seconds=1799.65, tokens=99999)
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            folder = Path(tmp) / "static"
            shutil.copytree(STATIC, folder)
            (folder / "bench.html").write_text(render(rows, web=True))
            with (
                patch("server.STATIC", folder),
                make_server(0, tmp + "/lab.db", True) as srv,
            ):
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                origin = f"http://127.0.0.1:{srv.server_port}"
                browser = pw.chromium.launch(channel="chrome")
                try:
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.on(
                        "console",
                        lambda msg: (
                            errors.append(msg.text)
                            if "Content Security Policy" in msg.text
                            else None
                        ),
                    )
                    for width in [320, 375, 414, 768, 980, 1440]:
                        page.set_viewport_size({"width": width, "height": 940})
                        page.goto(origin + "/dashboard.html")
                        self.assertTrue(
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth"
                            )
                        )
                        page.get_by_role("link", name="Research Bench").click()
                        page.wait_for_url(origin + "/bench.html")
                        self.assertNotIn("PRIVATE", page.content())
                        self.assertEqual(page.locator("svg.bar").count(), 5)
                        self.assertEqual(
                            page.locator("header").evaluate(
                                "e=>getComputedStyle(e).backgroundColor"
                            ),
                            "rgb(19, 47, 49)",
                        )
                        page.locator("summary").first.click()
                        self.assertTrue(page.locator("table").first.is_visible())
                        self.assertTrue(
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth"
                            )
                        )
                        page.get_by_role("link", name="Dashboard").click()
                        page.wait_for_url(origin + "/dashboard.html")
                    self.assertFalse(errors)
                finally:
                    browser.close()
                    srv.shutdown()
