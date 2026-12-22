import hashlib
import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import archive_task as archive


class ExportTests(unittest.TestCase):
    @patch("archive_task.api")
    def test_integrity(self, api):
        task = {"id": 3, "status": "accepted"}
        file = {
            "name": "../ignored",
            "sha256": hashlib.sha256(b"abc").hexdigest(),
            "id": 2,
        }
        api.side_effect = [[task], [file], {"content": "YWJj"}]
        with ZipFile(io.BytesIO(archive.snapshot("local", 3))) as z:
            self.assertEqual(z.read("files/2.bin"), b"abc")
            self.assertEqual(json.loads(z.read("manifest.json"))["task"], task)
        api.side_effect = [[task], [file], {"content": "Zg=="}]
        with self.assertRaises(ValueError):
            archive.snapshot("local", 3)
        api.side_effect = [[{"id": 3, "status": "review"}]]
        with self.assertRaises(ValueError):
            archive.snapshot("local", 3)

    @patch("archive_task.gh")
    def test_private_only(self, gh):
        gh.return_value = {"visibility": "public"}
        with self.assertRaises(ValueError):
            archive.publish("lab/docs", b"abc")
        gh.assert_called_once()
        gh.side_effect = [
            {"visibility": "private", "full_name": "lab/docs"},
            {
                "content": {
                    "sha": hashlib.sha1(b"blob 3\0abc").hexdigest(),
                    "html_url": "test",
                }
            },
        ]
        self.assertEqual(archive.publish("lab/docs", b"abc"), "test")
