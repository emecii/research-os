"""M32 and M33. Uses tiny hand-checkable tables, no agents or network."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from bench.verification import sanity, verify


class VerificationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.train = self.write("Train", [["D1", 0, 0, 1, 1, ""], ["D2", 1, 1, 2, 2]])
        self.test = self.write("Test", [["D2", 2, 2, 2], ["D1", 3, 3, 3]])
        self.pred = self.write("predictions", [["D1", 3, 3, 3], ["D2", 2, 2, 2]])

    def write(self, stem, rows):
        path = self.root / (stem + ".csv")
        with path.open("w", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_ALL)
            w.writerow(["id", *range(len(rows[0]) - 1)])
            w.writerows(rows)
        return path

    def test_independent_paired_scores(self):
        result = verify(self.train, self.test, self.pred, 2)
        self.assertTrue(result["ok"])
        self.assertEqual((result["smape"], result["mase"]), (0, 0))
        self.assertEqual((result["baseline_smape"], result["baseline_mase"]), (50, 1))
        self.assertEqual((result["wins"], result["ties"], result["losses"]), (1, 1, 0))
        self.assertEqual(result["baseline_copies"], 1)
        self.assertEqual(result["mean_gain_pp"], 50)
        self.assertTrue(result["beats_baseline"])
        self.assertEqual(result, verify(self.train, self.test, self.pred, 2))
        json.dumps(result, allow_nan=False)

    def test_train_only_no_test_feedback(self):
        before = sanity(self.train, self.pred, 2, 3)
        self.test.unlink()
        self.assertEqual(sanity(self.train, self.pred, 2, 3), before)
        self.assertTrue(before["ok"])
        self.assertNotIn("smape", before)

    def test_zero_warning_does_not_erase_score(self):
        pred = self.write("bad", [["D1", 0, 0, 0], ["D2", 0, 0, 0]])
        result = verify(self.train, self.test, pred, 2)
        self.assertTrue(result["ok"])
        self.assertIn("all_zero", result["flags"])
        self.assertIn("all_constant", result["flags"])
        self.assertEqual(result["zero_count"], 6)
        self.assertEqual(result["smape"], 200)
        self.assertEqual(result["mase"], 2.5)
        self.assertEqual(result["losses"], 2)

    def test_non_multiple_horizon_and_zero_pair(self):
        train = self.write("T", [["H1", 3, 4, 0, 2]])
        pred = self.write("P", [["H1", 0, 2, 0]])
        result = verify(train, pred, pred, 2)
        self.assertTrue(result["ok"])
        self.assertEqual(result["smape"], 0)
        self.assertEqual(result["flags"], ["baseline_copy"])
        self.assertFalse(result["beats_baseline"])

    def test_invalid_files(self):
        for bad in [
            [["D2", 1, 2, 3]],
            [["D1", 1, 2, 3], ["D1", 2, 2, 2]],
            [["D1", 1, 2, 3], ["D2", 2, 2]],
            [["D1", 1, 2, 3], ["D2", 2, 2, "inf"]],
            [["D1", 1, 2, 3], ["D2", 2, "", 2]],
            [["D1", 1, 2, 3], ["D2", 2, "NaN", 2]],
            [["D1", 1, 2, 3], ["D2", 2, 2, 2], ["D3", 1, 2, 3]],
        ]:
            with self.subTest(bad=bad):
                pred = self.write("invalid", bad)
                self.assertFalse(sanity(self.train, pred, 2, 3)["ok"])
                self.assertFalse(verify(self.train, self.test, pred, 2)["ok"])

    def test_no_interior_missing_or_undefined_scale(self):
        train = self.write("gap", [["D1", 0, "", 1, 2], ["D2", 1, 2, 3, 4]])
        self.assertFalse(sanity(train, self.pred, 2, 3)["ok"])
        flat = self.write("cycle", [["D1", 1, 2, 1, 2], ["D2", 1, 2, 3, 4]])
        self.assertIn("MASE", verify(flat, self.test, self.pred, 2)["feedback"])

    def test_feedback_never_echoes_untrusted_values_or_paths(self):
        bad = self.write("secret", [["D1", 0, "DO NOT ECHO", 1], ["D2", 2, 2, 3]])
        self.assertNotIn("DO NOT ECHO", str(sanity(self.train, bad, 2, 3)))
        link = self.root / "link"
        link.symlink_to(self.pred)
        self.assertFalse(sanity(self.train, link, 2, 3)["ok"])
        self.assertNotIn(
            str(self.root), str(sanity(self.train, self.root / "missing", 2, 3))
        )
