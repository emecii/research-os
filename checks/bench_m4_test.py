"""Run via python3 -m unittest checks.bench_m4_test from the repository root."""

import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench import m4


class HourlyJudge(unittest.TestCase):
    def test_metrics(self):
        self.assertEqual(m4._metrics([0, 1] * 24, [0, 3] * 24, 2), (50, 0.5))
        self.assertEqual(m4._metrics([-1] * 48, [1] * 48, 2), (200, 1))

    def test_reject_invalid_forecasts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.csv"
            row = ["H1"] + [0] * 48
            for malformed in (
                [row, row],
                [row[:-1]],
                [["H415"] + [0] * 48],
                [],
                [row[:-1] + ["NaN"]],
                [row[:-1] + ["inf"]],
                [row[:-1] + [""]],
            ):
                with self.subTest(malformed=malformed), patch.object(m4, "IDS", {"H1"}):
                    with path.open("w", newline="") as f:
                        csv.writer(f).writerows([list(range(49)), *malformed])
                    with self.assertRaises(ValueError):
                        m4._read(path)

    def test_hash_pins(self):
        for digest in (m4.TRAIN_SHA256, m4.TEST_SHA256):
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                m4._read(__file__, digest)

    def test_series_alignment_and_repeated_day(self):
        train = {"A": (0,) * 24 + (1,) * 24, "B": (1,) * 24 + (2,) * 24}
        test = {"B": (2,) * 48, "A": (3,) * 48}
        with patch.object(m4, "_read", side_effect=[train, test, test]):
            result = m4.score("train", "test", "predictions")
        self.assertEqual(
            result,
            {
                "smape": 0,
                "mase": 0,
                "baseline_smape": 50,
                "baseline_mase": 1,
                "wins": 1,
                "ties": 1,
                "losses": 0,
                "series": 2,
                "zero_count": 0,
                "baseline_copies": 1,
            },
        )


class DegenerateForecast(unittest.TestCase):
    def test_flag_even_when_reproducible(self):
        train = {"H1": (0,) * 24 + (5,) * 24}
        targets = {"H1": (10,) * 48}
        outputs = {"H1": (0,) * 48}
        with patch.object(m4, "_read", side_effect=[train, targets, outputs]):
            result = m4.score("train", "test", "forecast")
        self.assertEqual(result["zero_count"], 48)
        self.assertEqual(result["smape"], 200)
