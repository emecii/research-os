import importlib.util
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

import lab_access


@unittest.skipUnless(
    importlib.util.find_spec("starlette") and importlib.util.find_spec("httpx"),
    "optional deployment dependencies",
)
class GatewayTests(unittest.TestCase):
    def test_private_gateway(self):
        from starlette.testclient import TestClient
        from gateway import application

        with tempfile.TemporaryDirectory() as tmp:
            path = tmp + "/lab.db"
            token = lab_access.issue(path, "abc", "Professor", "lead")
            with self.assertRaises(ValueError):
                application(path, "http://untrusted.test")
            origin = "https://107.170.16.15"
            with TestClient(application(path, origin), base_url=origin) as c:
                self.assertTrue(c.get("/healthz").json()["ready"])
                self.assertIn("Research OS", c.get("/").text)
                self.assertEqual(c.get("/api/tasks").status_code, 401)
                self.assertEqual(c.get("/api/mac-preview").status_code, 401)
                c.headers.update({"Authorization": "Bearer " + token})
                self.assertEqual(c.get("/api/session").json()["project"], "abc")
                with patch("server.STATIC", Path(tmp) / "static"):
                    self.assertEqual(c.get("/api/mac-preview").status_code, 404)
                    directory = Path(tmp) / "downloads"
                    directory.mkdir()
                    archive = directory / "Research-OS-preview.zip"
                    archive.write_bytes(b"test archive")
                    self.assertEqual(c.get("/downloads/" + archive.name).status_code, 404)
                    self.assertTrue(c.get("/mac-availability").json()["available"])
                    self.assertTrue(c.get("/api/session").json()["mac_preview"])
                    other = "https://other.example"
                    with TestClient(application(path, other), base_url=other) as alternate:
                        alternate.headers.update({"Authorization": "Bearer " + token})
                        self.assertFalse(alternate.get("/mac-availability").json()["available"])
                        self.assertNotIn("mac_preview", alternate.get("/api/session").json())
                        self.assertEqual(alternate.get("/api/mac-preview").status_code, 404)
                    result = c.get("/api/mac-preview")
                    self.assertEqual(result.content, archive.read_bytes())
                    self.assertEqual(result.headers["content-type"], "application/zip")
                    self.assertIn("attachment", result.headers["content-disposition"])
                    self.assertEqual(result.headers["cache-control"], "no-store")
                    worker = lab_access.issue(path, "abc", "Test worker", "worker")
                    self.assertEqual(c.get("/api/mac-preview", headers={
                        "Authorization": "Bearer " + worker
                    }).status_code, 403)
                for header in ("origin", "host"):
                    self.assertEqual(
                        c.get("/api/tasks", headers={header: "foreign"}).status_code,
                        403,
                    )
                self.assertEqual(
                    c.post("/api/tasks", json={"data": "x" * 530000}).status_code, 413
                )
                self.assertEqual(c.post("/api/tasks", content="abc").status_code, 415)
                self.assertEqual(
                    c.post("/api/demo", json={}).json()["status"], "review"
                )
                self.assertIn(
                    "frame-ancestors", c.get("/").headers["content-security-policy"]
                )
                lab_access.revoke(path, 1)
                self.assertEqual(c.get("/api/tasks").status_code, 401)
