"""Offline report regressions. Run with python -m unittest checks.bench_report_test."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.report import render

OK = {
    "arm": "Codex",
    "model": "test-model",
    "trial": 1,
    "tokens": 12500,
    "cached": 400,
    "output_tokens": 2200,
    "smape": 12.0,
    "mase": 1.11,
    "baseline_smape": 13.91227,
    "baseline_mase": 1.193210,
    "first_seconds": 40,
    "seconds": 55,
    "status": "ok",
    "replay": True,
    "wins": 218,
    "attempts": 1,
}
FAIL = dict(
    OK,
    trial=2,
    status="time_limit",
    smape=0,
    mase=None,
    seconds=1800,
    replay=False,
    tokens=None,
)


class BenchmarkReport(unittest.TestCase):
    def test_failure_cost_and_missing_tokens(self):
        page = render([FAIL, OK])
        self.assertIn("1 of 2 scored", page)
        self.assertIn("927.5 s", page)
        self.assertIn("12,500", page)
        self.assertIn("(1/2)", page)
        self.assertIn("time_limit", page)
        self.assertIn("12.000%", page)
        self.assertNotIn("6.000%", page)
        self.assertIn("<td>2</td><td>1</td><td>1</td><td>1</td>", page)

    def test_escape_and_missing(self):
        page = render(
            [
                {
                    "arm": "Claude Code",
                    "model": "<script>hi()</script>",
                    "status": "<img>",
                    "trial": None,
                }
            ]
        )
        self.assertNotIn("<script>", page)
        self.assertNotIn("<img>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("0 of 1 scored", page)
        self.assertIn("No runs recorded", render([]))

    def test_threshold(self):
        page = render(
            [dict(OK, smape=OK["baseline_smape"]), dict(OK, trial=2, mase=1.4)]
        )
        self.assertIn("<td>2</td><td>2</td><td>2</td><td>0</td>", page)

    def test_inconsistent_baseline(self):
        with self.assertRaises(ValueError):
            render([OK, dict(FAIL, baseline_mase=2)])

    def test_command(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "in.json"
            dst = Path(folder) / "index.html"
            src.write_text(json.dumps([OK]))
            subprocess.run(
                [sys.executable, ROOT / "bench/report.py", src, dst], check=True
            )
            self.assertEqual(dst.read_text(), render([OK]))


if __name__ == "__main__":
    unittest.main()
