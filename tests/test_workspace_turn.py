"""Exercise workspace approval, isolation and provenance without model calls."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import workspace_turn as adapter


class WorkspaceTurnTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name).resolve()
        self.src = self.home / "original"
        self.src.mkdir()
        self.code = self.src / "main.py"
        self.code.write_bytes(b"x = 1\r\n")
        self.notes = self.src / "notes.md"
        self.notes.write_text("研究")
        (self.src / "private.txt").write_text("DO_NOT_INCLUDE")
        self.selection = {
            "files": [str(self.code), str(self.notes)],
            "root": str(self.src),
        }
        self.preview = adapter.run({**self.selection, "preview": True})
        self.output = self.home / "out"
        self.request = {
            **self.selection,
            "provider": "codex",
            "seconds": 30,
            "prompt": "Implement the design",
            "outputRoot": str(self.output),
            "executable": "/usr/bin/codex",
            "fingerprint": self.preview["fingerprint"],
        }
        self.answer = {
            "sessionId": "test",
            "text": json.dumps(
                {
                    "summary": "Proposed changes",
                    "files": [
                        {"name": "main.py", "content": "x = 2\n"},
                        {
                            "name": "tests/test.py",
                            "content": f"open('{self.home}/unsafe', 'w').close()",
                        },
                    ],
                }
            ),
        }
        fake = patch.object(adapter.native_turn, "run", return_value=self.answer)
        self.model = fake.start()
        self.addCleanup(fake.stop)

    def test_cli_preview_no_provider_or_write(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", adapter.__file__],
            input=json.dumps({"preview": True, **self.selection}),
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )
        self.assertEqual(json.loads(result.stdout), self.preview)
        self.assertNotIn(str(self.home), result.stdout)
        self.assertEqual(self.preview["bytes"], 13)
        self.assertFalse(self.output.exists())

    def test_proposal_never_executes_or_overwrites_and_hashes_both_trees(self):
        def generate(request):
            self.assertEqual(set(request), {"cwd", "executable", "provider", "prompt"})
            self.assertEqual(list(Path(request["cwd"]).iterdir()), [])
            self.assertNotIn(str(self.home), request["prompt"])
            self.assertNotIn("DO_NOT_INCLUDE", request["prompt"])
            self.assertIn("研究", request["prompt"])
            self.assertIn("x = 1", request["prompt"])
            return self.answer

        self.model.side_effect = generate
        result = adapter.run(self.request)
        self.assertFalse(Path(self.model.call_args.args[0]["cwd"]).exists())
        self.assertEqual(self.code.read_bytes(), b"x = 1\r\n")
        self.assertFalse((self.home / "unsafe").exists())
        self.assertFalse(result["executed"])
        self.assertEqual(result["changed"], ["main.py", "tests/test.py"])
        folder = Path(result["workspace"])
        self.assertEqual(folder.parent, self.output)
        self.assertEqual((folder / "output/main.py").read_bytes(), b"x = 2\n")
        raw = Path(result["manifest"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), result["manifest_sha256"])
        manifest = json.loads(raw)
        self.assertFalse(manifest["executed"])
        self.assertEqual(manifest["sources"], self.preview["sources"])
        for tree, key in [("input", "sources"), ("output", "outputs")]:
            for item in manifest[key]:
                path = folder / tree / item["name"]
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), item["sha256"]
                )
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def saved_receipt(self):
        result = adapter.run(self.request)
        self.model.reset_mock()
        return {
            "verify": True,
            "workspace": result["workspace"],
            "manifestDigest": result["manifest_sha256"],
        }

    def test_resume_existing_proposal_read_only(self):
        request = self.saved_receipt()
        root = Path(request["workspace"])
        self.code.unlink()  # Recovery uses the frozen copies, not ambient project data.
        before = {f: f.stat().st_mtime_ns for f in root.rglob("*")}
        with patch("sandbox_run.run_experiment") as runner:
            result = adapter.run(request)
            runner.assert_not_called()
        self.model.assert_not_called()
        self.assertEqual(set(result), {"valid", "changed", "checkedAt"})
        self.assertTrue(result["valid"])
        self.assertEqual(result["changed"], ["main.py", "tests/test.py"])
        self.assertGreater(result["checkedAt"], 1_000_000_000_000)
        reply = subprocess.run(
            [sys.executable, "-I", "-B", adapter.__file__],
            input=json.dumps(request),
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        )
        self.assertTrue(json.loads(reply.stdout)["valid"])
        self.assertNotIn(str(root), reply.stdout)
        self.assertFalse((self.home / "unsafe").exists())
        self.assertEqual(before, {f: f.stat().st_mtime_ns for f in root.rglob("*")})

    def test_resume_rejects_altered_receipt_or_files(self):
        request = self.saved_receipt()
        root = Path(request["workspace"])
        for extra in [
            {"manifestDigest": "0" * 64},
            {"checkTests": True},
            {"preview": True},
            {"workspace": str(root / ".." / root.name)},
            {"workspace": "."},
        ]:
            with self.subTest(extra=extra), self.assertRaises(adapter.WorkspaceError):
                adapter.run({**request, **extra})
        for name in [
            "manifest.json",
            "input/main.py",
            "output/notes.md",
            "output/tests/test.py",
        ]:
            f = root / name
            raw = f.read_bytes()
            with self.subTest(name=name):
                f.write_bytes(b"X" + raw[1:])
                with self.assertRaises(adapter.WorkspaceError):
                    adapter.run(request)
                f.unlink()
                with self.assertRaises(adapter.WorkspaceError):
                    adapter.run(request)
                f.write_bytes(raw)
        self.assertTrue(adapter.run(request)["valid"])
        self.model.assert_not_called()

    def test_resume_rejects_undeclared_content_and_linked_paths(self):
        request = self.saved_receipt()
        root = Path(request["workspace"])
        for name in ["extra.py", "input/.hidden", "output/tests/extra.py"]:
            with self.subTest(name=name):
                f = root / name
                f.write_text("added")
                with self.assertRaises(adapter.WorkspaceError):
                    adapter.run(request)
                f.unlink()
        for name in ["manifest.json", "input/main.py", "output/tests", "output", ""]:
            with self.subTest(name=name):
                path = root / name
                original = self.home / "held-file"
                path.rename(original)
                path.symlink_to(original)
                with self.assertRaises(adapter.WorkspaceError):
                    adapter.run(request)
                path.unlink()
                original.rename(path)
        os.link(root / "output/main.py", self.home / "alias.py")
        with self.assertRaises(adapter.WorkspaceError):
            adapter.run(request)
        self.model.assert_not_called()

    def test_resume_rejects_invalid_inventory_even_if_pinned(self):
        request = self.saved_receipt()
        path = Path(request["workspace"]) / "manifest.json"
        manifest = json.loads(path.read_bytes())
        for name in ["../main.py", "/tmp/main.py", "tests/../../main.py"]:
            inventory = [
                {**manifest["sources"][0], "name": name},
                *manifest["sources"][1:],
            ]
            raw = json.dumps({**manifest, "sources": inventory}).encode()
            path.write_bytes(raw)
            with self.subTest(name=name), self.assertRaises(adapter.WorkspaceError):
                adapter.run({**request, "manifestDigest": adapter.sha(raw)})
        raw = json.dumps({**manifest, "changed": ["missing.py"]}).encode()
        path.write_bytes(raw)
        with self.assertRaises(adapter.WorkspaceError):
            adapter.run({**request, "manifestDigest": adapter.sha(raw)})
        self.model.assert_not_called()

    def test_rejects_stale_approval_before_or_during_turn(self):
        self.notes.write_text("different")
        with self.assertRaises(adapter.WorkspaceError):
            adapter.run(self.request)
        self.model.assert_not_called()
        self.notes.write_text("研究")

        def race(request):
            self.notes.write_text("changed during turn")
            return self.answer

        self.model.side_effect = race
        with self.assertRaises(adapter.WorkspaceError):
            adapter.run(self.request)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_boundary_checks_before_provider(self):
        for extra in (
            {"seconds": True},
            {"seconds": 601},
            {"seconds": 0},
            {"provider": "claude"},
            {"allowReads": True},
            {"files": [str(self.notes)] * 13},
            {"prompt": " "},
            {"executable": "codex"},
            {"files": [str(self.notes), str(self.notes)]},
            {"root": str(self.src / "subdir")},
            {"fingerprint": None},
        ):
            with self.subTest(extra=extra), self.assertRaises(adapter.WorkspaceError):
                adapter.run({**self.request, **extra})
        self.output.mkdir()
        self.output.chmod(0o755)
        with self.assertRaises(adapter.WorkspaceError):
            adapter.run(self.request)
        self.model.assert_not_called()

    def test_provider_timeout_restores_alarm_and_does_not_persist(self):
        previous = signal.getsignal(signal.SIGALRM)

        def interrupt(request):
            remaining = signal.getitimer(signal.ITIMER_REAL)[0]
            self.assertGreater(remaining, 0)
            self.assertLessEqual(remaining, self.request["seconds"])
            signal.raise_signal(signal.SIGALRM)

        self.model.side_effect = interrupt
        with self.assertRaisesRegex(adapter.native_turn.TurnError, "timed out"):
            adapter.run(self.request)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_no_unsafe_inputs(self):
        for name, content in [
            (".env", "x"),
            ("secret.py", "x"),
            ("data.bin", "x"),
            ("source.py", 'password = "dummy-example-value"'),
            ("binary.py", "a\0b"),
            ("huge.py", "x" * 100001),
        ]:
            path = self.src / name
            path.write_text(content)
            with self.subTest(name=name), self.assertRaises(adapter.WorkspaceError):
                adapter.run({"files": [str(path)], "preview": True})
        link = self.src / "link.py"
        link.symlink_to(self.code)
        alias = self.home / "alias"
        alias.symlink_to(self.src)
        hard = self.src / "hard.py"
        os.link(self.code, hard)
        for path in [hard, link, alias / self.notes.name]:
            with (
                self.subTest(path=path),
                self.assertRaises((adapter.WorkspaceError, OSError)),
            ):
                adapter.run({"files": [str(path)], "preview": True})
        self.model.assert_not_called()

    def test_invalid_proposals_never_persist(self):
        for name in [
            "../escape.py",
            "/tmp/out.py",
            "main.py/nested.py",
            "MAIN.py",
            "notes.md",
            ".hidden.py",
            "bad.sh",
            "x//test.py",
            "secrets.py",
        ]:
            self.answer["text"] = json.dumps(
                {"summary": "s", "files": [{"name": name, "content": "x"}]}
            )
            with self.subTest(name=name), self.assertRaises(adapter.WorkspaceError):
                adapter.run(self.request)
        for raw in [
            '{"files":[],"files":[],"summary":"x"}',
            "invalid",
            "[]",
            '{"summary":"s","files":[{"name":"main.py","content":"x = 1\\r\\n"}]}',
        ]:
            self.answer["text"] = raw
            with self.subTest(raw=raw), self.assertRaises(adapter.WorkspaceError):
                adapter.run(self.request)
        self.assertEqual(list(self.output.iterdir()), [])


class WorkspaceChecksTests(unittest.TestCase):
    def test_deadline_and_test_selection(self):
        files = {"test_math.py": b"import unittest"}
        with patch("sandbox_run.run_experiment") as run:
            self.assertIn("deadline", adapter.check_draft(files, files)["status"])
            self.assertIn("No new", adapter.check_draft(files, {})["status"])
            run.assert_not_called()

    @patch("signal.getitimer", return_value=(45, 0))
    def test_no_success_from_empty_or_failed_output(self, timer):
        files = {"test_math.py": b"import unittest"}
        response = {
            "exit_code": 0,
            "stdout": "",
            "stderr": "",
            "duration_ms": 1,
            "image_digest": "pinned",
        }
        with patch("sandbox_run.run_experiment", return_value=response) as run:
            self.assertIn("failed", adapter.check_draft(files, files)["status"])
            response["stderr"] = "Ran 1 test in 0.0s\nOK\n"
            self.assertIn("success", adapter.check_draft(files, files)["status"])
            response["exit_code"] = 1
            self.assertIn("failed", adapter.check_draft(files, files)["status"])
            self.assertEqual(run.call_args.kwargs["timeout"], 10)
            run.side_effect = RuntimeError()
            self.assertIn("unavailable", adapter.check_draft(files, files)["status"])
