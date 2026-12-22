"""Use RESEARCH_OS_DOCKER_TEST=1 to also exercise the pinned local image."""

import hashlib
import json
import os
import subprocess
import unittest
from unittest.mock import patch

import sandbox_run as box


def source(code="print(42)"):
    return [{"name": "experiment.py", "content": code}]


class SandboxPolicy(unittest.TestCase):
    def test_no_command_for_invalid_input(self):
        with patch.object(box.subprocess, "check_output") as cli:
            for filename in [
                "../other",
                "/mnt/input",
                "foo\\bar",
                "OUTPUT",
                " ",
                ".",
                "experiment.PY",
            ]:
                with self.subTest(filename=filename), self.assertRaises(ValueError):
                    box.run_experiment(source() + [{"name": filename, "content": ""}])
            for invalid in [True, 61, 0, "1"]:
                with self.assertRaises(ValueError):
                    box.run_experiment(source(), timeout=invalid)
            with self.assertRaises(ValueError):
                box.run_experiment(source("x" * 64_001))
            with self.assertRaises(ValueError):
                box.run_experiment(source(), "--help")
            cli.assert_not_called()

    @patch.dict(os.environ, DOCKER_HOST="tcp://other:2375")
    def test_no_remote_docker_or_host_execution(self):
        with (
            patch.object(box.worker, "invoke") as invoke,
            self.assertRaises(RuntimeError),
        ):
            box.run_experiment(source())
        invoke.assert_not_called()

    @patch.dict(os.environ, DOCKER_HOST="unix:///var/run/docker.sock")
    def test_only_pinned_image_no_fallback(self):
        with patch.object(box.worker, "invoke") as invoke:
            with (
                patch.object(
                    box.subprocess, "check_output", side_effect=FileNotFoundError
                ),
                self.assertRaises(RuntimeError),
            ):
                box.run_experiment(source())
            with (
                patch.object(
                    box.subprocess,
                    "check_output",
                    return_value=f"sha256:{'0' * 64} linux/amd64",
                ),
                self.assertRaises(RuntimeError),
            ):
                box.run_experiment(source(), image_id="attacker/image:latest")
            invoke.assert_not_called()

    @patch.dict(os.environ, DOCKER_HOST="unix:///var/run/docker.sock")
    def test_outer_deadline_forces_removal(self):
        with (
            patch.object(box, "_resolve", return_value=("id", "linux/arm64")),
            patch.object(
                box.worker, "invoke", side_effect=subprocess.TimeoutExpired("docker", 6)
            ) as invoke,
            patch.object(box.subprocess, "run") as cleanup,
        ):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                box.run_experiment(source("secret = 1"), timeout=1)
            command, payload, deadline = invoke.call_args.args
            self.assertIn("secret = 1", payload)
            self.assertNotIn("secret = 1", " ".join(command))
            self.assertEqual(deadline, 6)
            self.assertEqual(
                cleanup.call_args.args[0][-3:],
                ["rm", "-f", command[command.index("--name") + 1]],
            )
            for flag in [
                "--pull=never",
                "--cap-drop=ALL",
                "--network=none",
                "--read-only",
                "--user=65534:65534",
                "--security-opt=no-new-privileges:true",
                "--pids-limit=32",
                "--cpus=1",
                "--memory=256m",
                box.IMAGE,
            ]:
                self.assertIn(flag, command)
            for flag in ["--privileged", "-v", "--mount", "--volume"]:
                self.assertNotIn(flag, command)

    def test_revalidate_container_data(self):
        valid = {"exit_code": 0, "stdout": "", "stderr": "", "files": []}
        for update in [
            {"files": [{"name": "../test", "content": "x"}]},
            {"files": [{"name": "out", "content": "x", "sha256": "bad"}]},
            {"files": [{"name": "out", "content": "é" * 16_001}]},
            {"stdout": "a" * 16_001},
            {"exit_code": False},
            {"platform": "forged"},
        ]:
            with self.assertRaises(ValueError):
                box._decode(json.dumps({**valid, **update}))


@unittest.skipUnless(
    os.getenv("RESEARCH_OS_DOCKER_TEST") == "1",
    "Requires local Docker and pinned Python image",
)
class LiveSandbox(unittest.TestCase):
    def test_real_isolation_and_replay(self):
        code = """
import os, pathlib, socket
from pathlib import Path
assert os.getuid() == 65534
assert not Path('/var/run/docker.sock').exists()
assert not any('proxy' in key.lower() or key.startswith('RESEARCH_OS') for key in os.environ)
assert not Path('/proc/net/route').read_text().splitlines()[1:]
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    try:
        s.connect(('192.0.2.1', 1))
    except OSError:
        pass
    else:
        raise AssertionError('Unexpected outbound route')
assert os.statvfs('/').f_flag & os.ST_RDONLY
assert 'NoNewPrivs:\\t1' in Path('/proc/self/status').read_text()
assert Path('/sys/fs/cgroup/memory.max').read_text().strip() == '268435456'
assert Path('/sys/fs/cgroup/pids.max').read_text().strip() == '32'
assert len(os.sched_getaffinity(0)) >= 1
assert Path('/sys/fs/cgroup/cpu.max').read_text().split()[0] != 'max'
data = [int(i) for i in Path('input.csv').read_text().split(',')]
Path('output/summary.txt').write_text(str(sum(data)))
print('done')
"""
        files = source(code) + [{"name": "input.csv", "content": "1,3,5,7"}]
        first = box.run_experiment(files)
        self.assertEqual(first["exit_code"], 0, first["stderr"])
        self.assertEqual(first["stdout"], "done\n")
        self.assertEqual(
            first["files"],
            [
                {
                    "name": "summary.txt",
                    "content": "16",
                    "sha256": hashlib.sha256(b"16").hexdigest(),
                }
            ],
        )
        again = box.run_experiment(files, image_id=first["image_id"])
        self.assertEqual(first["files"], again["files"])
        self.assertEqual(first["platform"], again["platform"])

    def test_heartbeat_stops_a_running_container(self):
        def cancel():
            raise InterruptedError("cancelled")

        with (
            patch.object(box.worker, "HEARTBEAT_SECONDS", 0.6),
            patch.object(box, "_command", wraps=box._command) as command,
            self.assertRaises(RuntimeError),
        ):
            box.run_experiment(source("import time; time.sleep(10)"), heartbeat=cancel)
        name = command.call_args.args[1]
        self.assertEqual(
            subprocess.check_output(
                ["docker", "ps", "-aq", "--filter", "name=" + name]
            ),
            b"",
        )

    def test_bounds_and_failures(self):
        for code, expected in [
            ("import time; time.sleep(8)", "timed out"),
            ("print('x'*17000)", "log"),
            ("open('output/o', 'w').write('x'*32001)", "files"),
            ("import os; os.symlink('/etc/passwd','output/o')", "files"),
            ("import os; os.mkfifo('output/o')", "files"),
        ]:
            with (
                self.subTest(code=code),
                self.assertRaisesRegex(RuntimeError, expected),
            ):
                box.run_experiment(source(code), timeout=1)
        result = box.run_experiment(
            source("import sys; print('failed', file=sys.stderr); sys.exit(7)")
        )
        self.assertEqual(result["exit_code"], 7)
        self.assertEqual(result["stderr"], "failed\n")
