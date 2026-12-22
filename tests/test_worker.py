from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import worker

SPEC = (Path(__file__).resolve().parents[1] / "examples" / "research.md").read_text()


def options(**overrides):
    return SimpleNamespace(**({"url": "http://localhost", "id": None, "model": "demo",
                              "worker": "tester", "limit": 1, "timeout": 2,
                              "harness": "demo"} | overrides))


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(worker.parse_spec(SPEC), id=3, status="open")

    def test_summary(self):
        self.assertEqual(len(self.task["criteria"]), 3)
        result = worker.demo(self.task)["findings"]
        for phrase in ["n = 10", "Mean 13.000", "median 12.500",
                       "deviation 1.563", "Minimum 11.000", "maximum 16.000"]:
            self.assertIn(phrase, result)

    def test_unknown_constraints(self):
        with self.assertRaises(ValueError):
            worker.parse_spec(SPEC.replace("model: demo", "model: demo\ngpu: required"))

    def test_invalid_samples(self):
        for data in ["[1]", "[true, 2]", "[NaN, 1]", "[1, Infinity]", "null"]:
            with self.assertRaises(ValueError):
                worker.demo({"description": "Data: " + data})

    @patch("worker.api")
    def test_demo_skips_any_and_limits_work(self, api):
        api.side_effect = [[dict(self.task, id=4), self.task, dict(self.task, model="any", id=2)],
                           dict(self.task, lease="token"), {}, {}]
        worker.drain(options())
        self.assertEqual(api.call_count, 4)
        self.assertEqual(api.call_args_list[1].args[1], "/3/claim")
        self.assertEqual(api.call_args.args[1], "/3/submit")
        self.assertEqual(api.call_args.kwargs["lease"], "token")

    @patch("worker.api")
    def test_failure_releases_claim(self, api):
        api.side_effect = [[self.task], dict(self.task, description="", lease="token"), {}, {}]
        with self.assertRaises(ValueError):
            worker.drain(options())
        self.assertEqual(api.call_args.args[1], "/3/release")

    def test_custom_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "test-worker"
            exe.write_text("#!/usr/bin/env python3\nimport json, sys\n"
                           "task=json.load(sys.stdin)\nassert 'lease' not in task\n"
                           "print(json.dumps({'findings': task['title']}))\n")
            exe.chmod(0o700)
            result = worker.execute(dict(self.task, lease="secret"),
                                    options(harness="custom", executable=exe))
            self.assertEqual(result, {"findings": self.task["title"], "artifacts": []})

    def test_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            worker.invoke([sys.executable, "-c", "import time; time.sleep(10)"], "", .1)

    @patch("worker.invoke", return_value="findings")
    def test_adapter_flags(self, invoke):
        for name, flag in [("claude", "--strict-mcp-config"), ("codex", "read-only")]:
            worker.execute(self.task, options(harness=name, model="configured-model"))
            command, payload, _ = invoke.call_args.args
            self.assertIn(flag, command)
            self.assertIn("configured-model", command)
            self.assertIn(self.task["title"], payload)

    def test_external_opt_in(self):
        proc = subprocess.run([sys.executable, worker.__file__, "run", "--harness", "claude",
                               "--model", "configured-model"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--allow-external", proc.stderr)

    def test_slow_provider_pulses_and_stops_on_lost_lease(self):
        def expired():
            raise RuntimeError("lease lost")

        with (
            patch("worker.HEARTBEAT_SECONDS", 0.05),
            self.assertRaisesRegex(RuntimeError, "lease lost"),
        ):
            worker.invoke(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                "work",
                2,
                heartbeat=expired,
            )

    def test_output_bound_and_large_bidirectional_payload(self):
        with self.assertRaisesRegex(ValueError, "exceeds"):
            worker.invoke([sys.executable, "-c", "print('z' * 2000000)"], "", 3)
        send = "χ" * 150000
        echoed = worker.invoke(
            [
                sys.executable,
                "-c",
                "import sys; print('y' * 131072); print(sys.stdin.read())",
            ],
            send,
            3,
        )
        self.assertEqual(echoed, "y" * 131072 + "\n" + send)

    def test_no_model_flags(self):
        for harness in ("codex", "claude"):
            with self.assertRaises(ValueError):
                worker.provider_command(harness, "--dangerously-skip-permissions")
