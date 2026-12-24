"""Test the packaged, isolated Studio experiment adapter from a foreign cwd."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "desktop" / "experiment_turn.py"


class ExperimentTurn(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        bundle = self.cwd / "runner"
        bundle.mkdir()
        for f in (SOURCE, ROOT / "sandbox_run.py", ROOT / "worker.py"):
            shutil.copy2(f, bundle)
        # An attacker-controlled cwd must not provide a runner.
        (self.cwd / "sandbox_run.py").write_text('raise RuntimeError("WRONG IMPORT")')
        self.adapter = bundle / SOURCE.name
        self.env = dict(os.environ, DOCKER_HOST="unix:///local-fixture", PATH=str(self.cwd))
        self.fake = self.cwd / "docker"
        self.fake.write_text(f"#!{sys.executable}\n" + r"""
import json, sys, time
from pathlib import Path
log = Path(__file__).resolve().parent / "docker.log"
args = sys.argv[1:]
if "inspect" in args:
    print("sha256:" + "a"*64 + " linux/arm64")
elif "run" in args:
    assert "--network=none" in args and "--read-only" in args and "--pull=never" in args
    assert "--user=65534:65534" in args and not any(arg.startswith("-v") for arg in args)
    job = json.load(sys.stdin)
    log.write_text(args[args.index("--name")+1])
    if job["timeout"] == 13:
        time.sleep(30)
    print(json.dumps(dict(exit_code=0, stdout="42", stderr="", files=[dict(name="value", content="42")])))
elif "rm" in args:
    assert args[-1] == log.read_text()
    log.write_text("removed")
else:
    sys.exit(1)
""")
        self.fake.chmod(0o700)
        self.files = [dict(name="experiment.py", content='open("forbidden","w").write("✎")')]

    def run_adapter(self, request, *, env=None, source=False):
        response = subprocess.run(
            [sys.executable, "-I", "-B", "-u", SOURCE if source else self.adapter],
            input=json.dumps(request), text=True, capture_output=True,
            cwd=self.cwd, env=self.env if env is None else env, timeout=35, check=True)
        self.assertEqual(response.stderr, "")
        self.assertFalse((self.cwd / "forbidden").exists())
        return json.loads(response.stdout)

    def test_bundle_and_checkout_replay_provenance(self):
        for source in (False, True):
            data = self.run_adapter(dict(files=self.files), source=source)["result"]
            expected = self.files[0]["content"].encode()
            self.assertEqual(data["input_sha256"], {"experiment.py": hashlib.sha256(expected).hexdigest()})
            self.assertEqual(data["file_manifest"][0]["bytes"], len(expected))
            self.assertEqual(data["files"][0]["sha256"], hashlib.sha256(b"42").hexdigest())
            self.assertEqual(data["timeout"], 20)
            self.assertEqual(data["platform"], "linux/arm64")
            self.assertIn("error", self.run_adapter(dict(files=self.files, image_id="sha256:"+"b"*64)))

    def test_fail_closed(self):
        for options in (dict(timeout=True), dict(timeout=61), dict(entrypoint="bad.py"),
                        dict(image_id="python:latest"), dict(command="ls"), dict(files=[]),
                        dict(files=[dict(name="../bad.py", content="print(1)")])):
            self.assertIn("error", self.run_adapter({"files": self.files, **options}))
        self.assertIn("error", self.run_adapter({"files": self.files}, env=dict(self.env, PATH="")))
        self.assertFalse((self.cwd / "docker.log").exists())

    def test_cancellation_cleans_up_the_same_container(self):
        log = self.cwd / "docker.log"
        with subprocess.Popen([sys.executable, "-I", "-B", "-u", self.adapter], cwd=self.cwd,
                              env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            process.stdin.write(json.dumps(dict(files=self.files, timeout=13)))
            process.stdin.close()
            for _ in range(100):
                if log.exists() and log.read_text():
                    break
                time.sleep(.03)
            self.assertTrue(log.exists())
            process.terminate()
            process.wait(timeout=8)
            self.assertIn("stopped", json.loads(process.stdout.read())["error"])
            self.assertEqual(log.read_text(), "removed")

    @unittest.skipUnless(os.environ.get("RESEARCH_OS_DOCKER_TEST") == "1", "requires pinned local Docker")
    def test_real_replay(self):
        files = [dict(name="experiment.py", content=(
            "from pathlib import Path\nimport os\nassert os.getuid()==65534\n"
            "Path('output/result.txt').write_text(str(int(Path('input.txt').read_text()) * 2))")),
            dict(name="input.txt", content="21")]
        first = self.run_adapter(dict(files=files), env=os.environ)["result"]
        self.assertEqual(first["exit_code"], 0)
        self.assertEqual(first["files"][0]["content"], "42")
        second = self.run_adapter(dict(files=files, image_id=first["image_id"]), env=os.environ)["result"]
        for receipt in (first, second):
            receipt.pop("duration_ms")
        self.assertEqual(first, second)
