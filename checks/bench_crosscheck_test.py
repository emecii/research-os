"""Regression tests for the independent chronological audit and decimal judge."""

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench import crosscheck
from bench.verification import verify


class Chronology(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "Hourly"
        self.data.mkdir()
        history = list(range(1, 401))
        test = list(range(401, 449))
        train_hash = self.write(self.root / "Hourly-Train.csv", history)
        test_hash = self.write(self.root / "Hourly-Test.csv", test)
        specs = patch.dict(
            crosscheck.SPECS, {"Hourly": (96, 24, train_hash, test_hash)}
        )
        specs.start()
        self.addCleanup(specs.stop)
        series = history + test
        for i, part in enumerate(["early", "dev", "audit", "final"]):
            origin = 64 + i * 96
            self.write(self.data / (part + ".csv"), series[:origin])
            self.write(self.data / (part + "-target.csv"), series[origin : origin + 96])
        (self.data / "info.json").write_text(
            json.dumps(
                {
                    "name": "Hourly",
                    "n": 1,
                    "h": 96,
                    "season": 24,
                    "minimum": 64,
                    "max": 352,
                }
            )
        )
        self.forecast = self.root / "predictions.csv"
        self.write(self.forecast, [x - 12 for x in series[-96:]])

    def write(self, path, values):
        with path.open("w", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(["ID", *range(len(values))])
            writer.writerow(["H1", *values])
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_agreement(self):
        audit = crosscheck.crosscheck(self.data, self.forecast)
        self.assertEqual(audit["mase"], 0.5)
        self.assertEqual(audit["baseline_mase"], 2.5)
        ordinary = verify(
            self.data / "final.csv", self.data / "final-target.csv", self.forecast, 24
        )
        for key, score in audit.items():
            self.assertAlmostEqual(ordinary[key], score, places=12)
        self.assertEqual(crosscheck.check_splits(self.data)["windows"], 4)

    def test_future_point_in_validation(self):
        self.write(self.data / "dev.csv", range(1, 162))
        with self.assertRaisesRegex(ValueError, "dev boundary"):
            crosscheck.crosscheck(self.data, self.forecast)

    def test_wrong_test_target(self):
        self.write(self.data / "final-target.csv", range(352, 448))
        with self.assertRaisesRegex(ValueError, "final boundary"):
            crosscheck.check_splits(self.data)

    def test_changed_source(self):
        self.write(self.root / "Hourly-Test.csv", range(400, 448))
        with self.assertRaisesRegex(ValueError, "Changed M4 data"):
            crosscheck.check_splits(self.data)

    def test_missing_source_never_redownloaded(self):
        (self.root / "Hourly-Train.csv").unlink()
        with patch("bench.challenges.urlopen") as remote:
            with self.assertRaisesRegex(ValueError, "Stage both"):
                crosscheck.check_splits(self.data)
            remote.assert_not_called()

    def test_invalid_prediction(self):
        for outputs in [["NaN"] * 96, [5] * 95, ["bad"] * 96]:
            with self.subTest(first=outputs[0]):
                self.write(self.forecast, outputs)
                with self.assertRaises(ValueError):
                    crosscheck.crosscheck(self.data, self.forecast)
