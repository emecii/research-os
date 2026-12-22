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

    def test_native_schema_contract_with_local_cli_standins(self):
        import os

        # Exercise actual argv, cwd, stdout and stdin boundaries without provider requests.
        cli = """#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
def flag(name):
    return args[args.index(name) + 1]
assert not any(k.startswith('RESEARCH_OS_') for k in os.environ)
assert flag('--model') == 'example-model'
brief = json.loads(sys.stdin.read().split('Input JSON:\\n')[1])
assert 'lease' not in brief
claude = pathlib.Path(sys.argv[0]).name == 'claude'
if claude:
    assert '--safe-mode' in args and '--strict-mcp-config' in args
    assert flag('--tools') == '' and flag('--permission-mode') == 'dontAsk'
    assert flag('--output-format') == 'json'
    schema = json.loads(flag('--json-schema'))
else:
    assert args[-1] == '-' and flag('--sandbox') == 'read-only'
    assert 'shell_tool' in args and 'hooks' in args and 'apps' in args
    assert '--ignore-user-config' in args
    schema = json.loads(pathlib.Path(flag('--output-schema')).read_text())
assert schema['additionalProperties'] == False
data = {
    'plan': {'steps': [{'title':'Assess', 'instruction':'Count the observations.'}]},
    'execute': {'summary':'Three records', 'evidence':'Rows A, B, C.'},
    'verify': {'summary':'Verified', 'evidence':'All three are present.', 'verdict':'supported'}
}[brief['stage']]
assert set(schema['required']) == set(data)
if claude:
    data = dict(type='result', subtype='success', result='', is_error=False, structured_output=data)
print(json.dumps(data))
"""
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                RESEARCH_OS_TOKEN="private",
                PATH=tmp + os.pathsep + os.environ["PATH"],
            ),
        ):
            for provider in ("codex", "claude"):
                exe = Path(tmp) / provider
                exe.write_text(cli)
                exe.chmod(0o700)
                job = dict(
                    stage="plan",
                    objective="Count rows",
                    context="A, B, C",
                    max_steps=1,
                    lease="private",
                    results=[],
                )
                job.update(perform(job, provider, "example-model", 5))
                job.update(stage="execute", index=0)
                job["results"].append(perform(job, provider, "example-model", 5))
                job["stage"] = "verify"
                self.assertEqual(
                    perform(job, provider, "example-model", 5)["verdict"], "supported"
                )

    @patch("worker.invoke")
    def test_claude_error_envelope_cannot_be_a_finding(self, invoke):
        valid = dict(summary="Answer", evidence="Data", verdict="supported")
        invoke.return_value = json.dumps(
            dict(
                type="result",
                subtype="error_max_turns",
                structured_output=valid,
                is_error=True,
            )
        )
        with self.assertRaisesRegex(RuntimeError, "did not complete"):
            perform(run_to_review(), "claude", "model", 2)
        invoke.return_value = json.dumps(
            dict(type="result", subtype="success", result=json.dumps(valid))
        )
        self.assertEqual(perform(run_to_review(), "claude", "model", 2), valid)
