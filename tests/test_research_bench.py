"""CI contract for Research Bench. No provider, download or Docker needed."""

import tempfile
import unittest
from pathlib import Path

from bench.compare import compare
from bench.contest import program
from bench.lab import script
from bench.native import args
from bench.suite import ARMS, TASKS, confirmed, report


class ResearchBench(unittest.TestCase):
    def test_release_snapshot(self):
        import json

        from bench.suite_report import render

        root = Path(__file__).resolve().parents[1]
        rows = json.loads((root / "bench/reference.json").read_text())
        self.assertEqual(len(compare(rows, rows)), 6)
        self.assertEqual(
            render(rows, web=True), (root / "static/bench.html").read_text()
        )
        self.assertTrue(all(row["replay"] and row["independent"] for row in rows))

    def test_only_single_experiment_permission(self):
        for claude in [False, True]:
            cmd = args(claude, Path("."), Path("."), 9999)
            self.assertNotIn("--dangerously-skip-permissions", cmd)
            if claude:
                self.assertEqual(
                    cmd[cmd.index("--allowedTools") + 1], "mcp__bench__experiment"
                )
                self.assertIn("--strict-mcp-config", cmd)
                self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            else:
                self.assertIn(
                    'mcp_servers.bench.tools.experiment.approval_mode="approve"', cmd
                )
                self.assertIn("read-only", cmd)
                self.assertIn("shell_tool", cmd)

    def test_generated_program(self):
        code = program(
            "```python\ndef forecast(y,h,season): return np.resize(y[-season:], h)\n```"
        )
        body = script(code, 96, 24)
        compile(body, "experiment.py", "exec")
        self.assertNotIn("target.csv", body)
        self.assertIn("Train.csv", body)

    def test_judge_closed_and_disagreement(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            self.assertRaisesRegex(ValueError, "every trial"),
        ):
            report(Path(tmp))
        with self.assertRaisesRegex(ValueError, "disagrees"):
            confirmed({"smape": 1}, {"smape": 2})

    def test_ledger(self):
        rows = [
            {
                "problem": p,
                "arm": a,
                "status": "ok",
                "smape": 3,
                "mase": 1,
                "baseline_smape": 6,
                "baseline_mase": 2,
                "tokens": 100,
                "seconds": 2,
                "replay": True,
                "independent": True,
            }
            for p in TASKS.values()
            for a in ARMS.values()
        ]
        self.assertFalse(any(r["regressions"] for r in compare(rows, rows)))
        with self.assertRaises(ValueError):
            compare(rows, rows[:-1])
        other = [dict(r) for r in rows]
        other[0].update(replay=False, smape=4)
        self.assertEqual(sum(len(r["regressions"]) for r in compare(rows, other)), 2)
        other[1]["baseline_mase"] = 10
        with self.assertRaises(ValueError):
            compare(rows, other)
