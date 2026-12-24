"""Exercise the entire trial ledger with fake providers and no network calls."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench import __main__ as cli
from bench import blind, parallel


class TestLedger(unittest.TestCase):
    def test_frozen_blind_score_and_reentry(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            out = data / "results"
            reviews = data / "review"
            (data / "participant").mkdir()
            (data / "participant/research.md").write_text("public task")
            provider = {"model": "mock", "tokens": 15, "output_tokens": 3, "cached": 2}

            def sandbox(code, train, path, timeout):
                (path / "predictions.csv").write_text("frozen")
                (path / "report.json").write_text('{"test":1}')
                return {"seconds": 0.1, "image_id": "test", "ok": True, "feedback": ""}

            with (
                patch("bench.m4._read"),
                patch(
                    "bench.trial.ask",
                    return_value=(
                        json.dumps({"plan": "simple", "code": "pass"}),
                        provider,
                    ),
                ) as ask,
                patch("bench.adapters.execute", side_effect=sandbox) as execute,
                patch(
                    "bench.trial.studio.experiment_turn.sandbox_run.science_profile",
                    return_value={"packages": {}},
                ),
                patch(
                    "bench.m4.score",
                    return_value={
                        "smape": 12,
                        "mase": 1,
                        "wins": 232,
                        "baseline_smape": 13,
                        "baseline_mase": 1.2,
                    },
                ) as scoring,
            ):
                (data / "participant/Train.csv").write_text("train")
                with patch.object(sys, "argv", ["bench", str(data), str(out), "--run"]):
                    cli.main()
                self.assertEqual(ask.call_count, 9)
                self.assertEqual(execute.call_count, 18)
                scoring.assert_not_called()
                parallel.pending(data, out)
                self.assertEqual(ask.call_count, 9)
                blind.stage(out, reviews)
                packets = list(reviews.glob("*/experiment.py"))
                self.assertEqual(len(packets), 9)
                self.assertEqual(
                    sorted(f.name for f in packets[0].parent.iterdir()),
                    ["experiment.py", "report.json"],
                )
                (packets[0].parent / "audit.json").write_text('{"note":"<unsafe>"}')
                with patch.object(
                    sys,
                    "argv",
                    [
                        "bench",
                        str(data),
                        str(out),
                        "--score",
                        "--reviews",
                        str(reviews),
                    ],
                ):
                    cli.main()
                    self.assertEqual(scoring.call_count, 9)
                    self.assertIn("&lt;unsafe&gt;", (out / "report.html").read_text())
                    changed = out / "1-Codex/1/predictions.csv"
                    changed.write_text("modified")
                    with self.assertRaisesRegex(ValueError, "Frozen forecast changed"):
                        cli.main()
                    changed.write_text("frozen")
                    packets[0].write_text("wrong")
                    with self.assertRaisesRegex(ValueError, "Reviewed artifacts"):
                        cli.main()
