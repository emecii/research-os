import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.contest import compete
from bench.efficiency import RUNNERS, TASKS, score, summary
from bench.lab import script
from bench.routing import recipe, stop
from bench.team import run_team


def sample(error=9, **kwargs):
    row = {
        "smape": error,
        "mase": 1,
        "baseline_smape": 10,
        "baseline_mase": 1,
        "flags": [],
        **kwargs,
    }
    return {"score": error, "feedback": json.dumps({"folds": [row, row]})}


class EfficiencyTest(unittest.TestCase):
    def test_both_windows_required(self):
        self.assertTrue(stop([sample(9.5)]))
        self.assertFalse(stop([sample(9.51)]))
        self.assertFalse(stop([sample(mase=1.01)]))
        self.assertFalse(stop([sample(flags=["invalid"])]))
        self.assertFalse(stop([sample(8, flags=["negative"]), sample(9)]))
        self.assertFalse(stop([sample(baseline_smape=float("inf"))]))
        self.assertFalse(stop([{"score": 1, "feedback": "no metrics"}]))
        self.assertFalse(stop([{"score": None}]))
        self.assertFalse(
            stop(
                [
                    {
                        "score": 9,
                        "feedback": json.dumps(
                            {"folds": [json.loads(sample()["feedback"])["folds"][0]]}
                        ),
                    }
                ]
            )
        )

    def test_cached_workers_and_fallback(self):
        for error, expected in [(9, 0), (9.8, 200)]:

            def propose(role, feedback, limit, left):
                return role, 200 if role == "refine" else 0

            def validate(role, left, error=error):
                if role == "refine":
                    return 8, "repaired"
                return error, sample(error)["feedback"]

            r = run_team(propose, validate, stop_if=stop)
            self.assertEqual(r["tokens"], expected)
            self.assertEqual(r["best_role"], "refine" if expected else "explore")

    def test_recipes_compilable(self):
        for r in ["explore", "challenge"]:
            source = recipe(r)
            self.assertLessEqual(len(source), 6000)
            compile(script(source, 36, 12), "experiment.py", "exec")

    def test_no_model_when_early_stop(self):
        with tempfile.TemporaryDirectory() as tmp:

            def evaluate(data, dest, source, deadline):
                dest.mkdir()
                (dest / "candidate.py").write_text(source)
                return 9, sample()["feedback"]

            with (
                patch("bench.contest.ask") as ask,
                patch("bench.contest.evaluate", side_effect=evaluate),
                patch("bench.contest.run", return_value={"ok": True}),
            ):
                compete(Path(tmp), "Monthly", "fast")
                ask.assert_not_called()
                self.assertTrue((Path(tmp) / "Monthly-fast/finished.json").exists())

    def test_judge_sealed(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            self.assertRaisesRegex(ValueError, "Trial still open"),
        ):
            score(Path(tmp))

    def test_panel_guardrails(self):
        rows = [
            {
                "problem": n,
                "arm": a,
                "status": "ok",
                "replay": True,
                "independent": True,
                "seconds": 1 if k == "fast" else 2,
                "tokens": 1,
                "smape": 10,
                "mase": 1,
            }
            for n in TASKS
            for k, a in RUNNERS.items()
        ]
        self.assertTrue(summary(rows)["pass"])
        rows[-1]["smape"] = 10.51
        self.assertFalse(summary(rows)["pass"])
        rows[-1]["smape"] = 10
        rows[-1]["mase"] = 1.07
        self.assertFalse(summary(rows)["pass"])
        rows[-1]["mase"] = 1
        rows[-1]["replay"] = False
        self.assertTrue(summary(rows)["incomplete"])

    def test_public_snapshot(self):
        from bench.efficiency_report import render

        base = Path(__file__).resolve().parents[1]
        study = base / "bench/study03"
        rows = json.loads((study / "results.json").read_text())
        other = json.loads((study / "transfer.json").read_text())
        self.assertEqual(
            render(rows, other, web=True), (base / "static/efficiency.html").read_text()
        )
        for row in rows:
            row["model"] = "private-canary"
            row["issues"] = ["private-canary"]
        self.assertNotIn("private-canary", render(rows, other, web=True))
        self.assertIn("/efficiency.html", (base / "static/bench.html").read_text())

    def test_balanced_reuses_only_initial_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "data/Monthly").mkdir(parents=True)
            (base / "data/Monthly/info.json").write_text(
                json.dumps(
                    {
                        "name": "Monthly",
                        "season": 12,
                        "h": 36,
                        "n": 1,
                        "minimum": 120,
                        "max": 200,
                    }
                )
            )

            def fake(data, dest, code, deadline):
                dest.mkdir()
                (dest / "candidate.py").write_text(code)
                return 9, sample()["feedback"]

            with (
                patch(
                    "bench.contest.ask", return_value=("pass", {"tokens": 10})
                ) as model,
                patch("bench.contest.evaluate", side_effect=fake),
                patch("bench.contest.run", return_value={"ok": True}),
            ):
                compete(base, "Monthly", "balanced")
                self.assertEqual(model.call_count, 2)
                self.assertEqual(
                    json.loads((base / "Monthly-balanced/locked.json").read_text())[
                        "usage"
                    ]["tokens"],
                    20,
                )
