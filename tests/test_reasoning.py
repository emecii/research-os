from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from reasoning import perform, validate


QUESTION = "Does the candidate reduce latency, and is the result robust to outliers?"
INPUT = "Baseline: 15, 16, 15, 15, 17, 16, 15, 16\nCandidate: 11, 13, 12, 10, 11, 12, 13, 52"


def offline(job):
    return perform(job, "cpu", "cpu", 5)


def run_to_review(question=QUESTION, source=INPUT, limit=4):
    job = dict(
        stage="plan", objective=question, context=source, max_steps=limit, results=[]
    )
    job.update(offline(job))
    for i in range(len(job["steps"])):
        job.update(stage="execute", index=i)
        job["results"].append(offline(job))
    job["stage"] = "verify"
    return job


class ReasoningTests(unittest.TestCase):
    def test_reversal_and_budgets(self):
        for limit in [1, 2, 3, 4]:
            job = run_to_review(limit=limit)
            self.assertEqual(len(job["results"]), min(limit, 3))
            checked = offline(job)
            self.assertEqual(checked["verdict"], "supported")
            self.assertIn("1.125 to -3.714", checked["summary"])
            self.assertIn("Direction changed", checked["summary"])
            self.assertIn("remaining mean 11.714", checked["evidence"])

    def test_independent_arithmetic(self):
        job = run_to_review()
        with patch(
            "reasoning.statistics.mean", side_effect=AssertionError("executor reused")
        ):
            self.assertEqual(offline(job)["verdict"], "supported")
        with patch("reasoning.statistics.mean", return_value=500):
            wrong = run_to_review()
            self.assertEqual(offline(wrong)["verdict"], "disputed")

    def test_reject_bad_evidence(self):
        for key in ["evidence", "summary"]:
            job = run_to_review()
            job["results"][1][key] = "The candidate was 90% faster."
            result = offline(job)
            self.assertEqual(result["verdict"], "disputed")
            self.assertIn("1.125", result["evidence"])

    def test_omission_and_plan_drift(self):
        job = run_to_review()
        job["results"].pop()
        with self.assertRaises(ValueError):
            offline(job)
        job = run_to_review()
        job["steps"][0]["instruction"] = "Invent a new result."
        self.assertEqual(offline(job)["verdict"], "inconclusive")

    def test_one_sample_and_decimal_inputs(self):
        job = run_to_review("Summarize the sample", "Data: [-1, 0.10, 0.20, +.3]")
        self.assertEqual(len(job["steps"]), 1)
        result = offline(job)
        self.assertIn("median 0.150", result["summary"])
        self.assertIn("mean -0.100", result["summary"])

    def test_unknown_or_malformed_sources(self):
        for text in (
            "",
            "Study from 2024 had 15 participants",
            "x: [1,2,]",
            "1, NaN",
            "base: 1,2\nBase: 3,4",
            "1.1e900, 1.2",
            "1e-500, 1",
            "1,,2",
        ):
            self.assertEqual(
                offline(run_to_review(source=text))["verdict"], "inconclusive"
            )
        self.assertEqual(
            offline(run_to_review("When was this study published?"))["verdict"],
            "inconclusive",
        )

    def test_output_schema(self):
        step = {"title": "Check", "instruction": "Report n"}
        for stage, result in [
            ("plan", {"steps": []}),
            ("plan", {"steps": [step] * 2}),
            ("plan", {"steps": [step], "shell": "ls"}),
            (
                "plan",
                {
                    "steps": [
                        step,
                        dict(step, instruction="Identify coverage"),
                        dict(step, instruction="More"),
                    ]
                },
            ),
            ("execute", {"summary": "x", "evidence": " "}),
            ("execute", {"summary": "x", "evidence": "a" * 8001}),
            ("verify", {"summary": "x", "evidence": "y", "verdict": "passed"}),
            (
                "verify",
                {
                    "summary": "x",
                    "evidence": "y",
                    "verdict": "supported",
                    "lease": "secret",
                },
            ),
        ]:
            with self.subTest(stage=stage, result=list(result)):
                with self.assertRaises(ValueError):
                    validate(stage, result, 2)

    @patch("worker.invoke")
    def test_provider_contracts(self, invoke):
        job = dict(run_to_review(), lease="hidden-token", token="private-token")
        invoke.return_value = json.dumps(
            dict(
                verdict="inconclusive", summary="Missing inputs", evidence="No controls"
            )
        )
        heartbeat = lambda: None
        for harness, flag in [
            ("codex", "read-only"),
            ("claude", "--strict-mcp-config"),
        ]:
            self.assertEqual(
                perform(job, harness, "model", 2, heartbeat=heartbeat)["verdict"],
                "inconclusive",
            )
            command, payload, timeout = invoke.call_args.args
            self.assertIn(flag, command)
            self.assertNotIn("hidden-token", payload)
            self.assertNotIn("private-token", payload)
            self.assertIn("Independently derive", payload)
            self.assertEqual(invoke.call_args.kwargs["heartbeat"], heartbeat)
        invoke.return_value = "Results were great!"
        with self.assertRaises(ValueError):
            perform(job, "claude", "my-model", 2)

    def test_custom_adapter_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "fake-harness"
            exe.write_text(
                "#!/usr/bin/env python3\nimport json, sys\n"
                "j=json.load(sys.stdin)\nassert 'secret' not in j and j['stage']=='plan'\n"
                "print(json.dumps({'steps':[{'title':'Audit','instruction':'Count observations'}]}))\n"
            )
            exe.chmod(0o700)
            job = dict(
                stage="plan",
                max_steps=1,
                objective="Describe",
                context=INPUT,
                secret="private",
            )
            result = perform(job, "custom", "custom", 5, exe)
            self.assertEqual(result["steps"][0]["title"], "Audit")
