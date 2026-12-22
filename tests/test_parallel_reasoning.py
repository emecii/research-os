"""Contracts shared by distributed planners, executors and independent reviewers."""

import json
import unittest
from unittest.mock import patch

from reasoning import output_schema, perform, validate


BRIEF = dict(
    parallel=True,
    stage="plan",
    objective="Compare the average latency. Are the results robust to outliers?",
    context="Baseline: 1,2,3\nCandidate: 2,3,10",
    max_steps=3,
)


def cpu(**fields):
    return perform({**BRIEF, **fields}, "cpu", "cpu", 10)


class ParallelReasoning(unittest.TestCase):
    def test_cpu_steps_run_out_of_order_and_verify_in_plan_order(self):
        plan = cpu()
        self.assertEqual(plan["dependencies"], [[], [], []])
        findings = {
            index: cpu(**plan, stage="execute", index=index, results=[])
            for index in (2, 0, 1)
        }
        ordered = [findings[i] for i in range(3)]
        self.assertEqual(
            cpu(**plan, stage="verify", results=ordered)["verdict"], "supported"
        )
        self.assertEqual(
            cpu(**plan, stage="verify", results=list(findings.values()))["verdict"],
            "disputed",
        )
        with self.assertRaises(ValueError):
            cpu(**plan, stage="verify", results=ordered[:2])

    def test_plan_rejects_invalid_edges(self):
        plan = cpu()
        for deps in (
            None, [], [[], [], [], []], [[], None, []], [[0], [], []],
            [[], [1], []], [[], [2], [1]], [[], [], [-1]], [[], [], [0, 0]],
            [[], [], [False]], [[], [], [1.0]], [[], [], ["0"]], [[], [], [[]]],
        ):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                validate("plan", dict(plan, dependencies=deps), 3, parallel=True)
        with self.assertRaises(ValueError):
            validate("plan", {"steps": plan["steps"]}, 3, parallel=True)
        with self.assertRaises(ValueError):
            validate("plan", plan, 3)
        plan["dependencies"] = [[], [0], [1, 0]]
        self.assertEqual(validate("plan", plan, 3, parallel=True), plan)

    @patch("worker.invoke")
    def test_provider_contract_and_prerequisite_binding(self, invoke):
        plan = dict(cpu(), dependencies=[[], [], [1, 0]])
        findings = [
            dict(summary="Second", evidence="b"),
            dict(summary="First", evidence="a"),
        ]
        schema = output_schema("plan", parallel=True)
        self.assertEqual(schema["required"], ["steps", "dependencies"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            schema["properties"]["dependencies"]["items"]["items"], {"type": "integer"}
        )
        for harness in ("codex", "claude"):
            invoke.return_value = json.dumps(plan)
            self.assertEqual(perform(BRIEF, harness, "demo", 10), plan)
            command, prompt, _ = invoke.call_args.args
            self.assertIn("dependencies[i]", prompt)
            native_schema = (
                invoke.call_args.kwargs["output_schema"]
                if harness == "codex"
                else json.loads(command[command.index("--json-schema") + 1])
            )
            self.assertEqual(native_schema, schema)
            invoke.return_value = json.dumps(dict(summary="Done", evidence="ok"))
            job = dict(
                **BRIEF, **plan, index=2, results=findings, lease="private-lease"
            )
            job["stage"] = "execute"
            perform(job, harness, "demo", 10)
            payload = invoke.call_args.args[1]
            self.assertNotIn("private-lease", payload)
            self.assertIn("steps[dependencies[index][k]]", payload)
            brief = json.loads(payload.split("Input JSON:\n")[1])
            self.assertEqual(brief["dependencies"][2], [1, 0])
            self.assertEqual(brief["results"], findings)
            self.assertEqual(brief["index"], 2)

    @patch("worker.invoke")
    def test_wrong_assignment_rejected_before_invocation(self, invoke):
        plan = dict(cpu(), dependencies=[[], [], [0]])
        result = dict(summary="Finding", evidence="Data")
        for index, results in (
            (0, [result]), (2, []), (2, [result, result]), (False, []),
            (-1, []), (3, []), (None, []), (2, [None]), (2, None),
        ):
            job = dict(**BRIEF, **plan, index=index, results=results)
            job["stage"] = "execute"
            with self.subTest(index=index, results=results), self.assertRaises(ValueError):
                perform(job, "codex", "example", 10)
        invoke.assert_not_called()

    def test_literature_screen_depends_on_bibliography(self):
        for cap in (1, 2, 3):
            plan = cpu(literature_query="sampling", max_steps=cap)
            self.assertEqual(plan["dependencies"], [[], [0]][:cap])
