import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from bench.autopilot import launch, read, score, select, summarize

HERE = Path(__file__).resolve().parents[1] / "bench/study04"


class AutopilotBenchTest(unittest.TestCase):
    def test_evidence(self):
        rows = read(HERE / "results.json")
        self.assertEqual(summarize(rows), read(HERE / "summary.json"))
        for row in rows:
            self.assertLessEqual(row["tokens"], 100000)
            self.assertLessEqual(row["seconds"], 1800)
            self.assertLessEqual(row["attempts"], 3)
            self.assertTrue(row["independent"] and row["replay"])
        with self.assertRaises(ValueError):
            summarize(rows[:-1])
        with self.assertRaises(ValueError):
            summarize(rows[:-1] + rows[:1])

    def test_missing_and_intervened(self):
        rows = copy.deepcopy(read(HERE / "results.json"))
        rows[0].update(status="failed", tokens=None)
        rows[1]["human_replies"] = 1
        report = summarize(rows)
        self.assertEqual(report[rows[0]["arm"]]["verified"], 1)
        self.assertIsNone(report[rows[0]["arm"]]["smape"])
        self.assertIsNone(report[rows[0]["arm"]]["tokens"])
        self.assertEqual(report[rows[1]["arm"]]["unattended_verified"], 1)

    @unittest.skipUnless(shutil.which("node"), "Supervisor needs Node")
    def test_native_policy(self):
        self.assertEqual(
            select(
                [
                    {"role": "invalid", "status": "invalid", "score": 0},
                    {"role": "challenge", "status": "ok", "score": 2},
                    {"role": "refine", "status": "ok", "score": 1},
                ]
            ),
            "refine",
        )
        self.assertIsNone(select([]))

    def test_sealed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                score(Path(directory))
            with self.assertRaises(ValueError):
                launch(Path(directory), ["autopilot", "autopilot"])
