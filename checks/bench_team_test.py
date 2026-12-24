"""No provider credentials required for exercising adaptive team scheduling."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from bench.team import run_team


class AdaptiveTeam(unittest.TestCase):
    def test_parallel_refinement_private_ledger(self):
        meeting = threading.Barrier(2, timeout=2)
        calls = {}

        def propose(role, feedback, limit, remaining):
            calls[role] = (feedback, limit, remaining)
            if role != "refine":
                meeting.wait()
            return f"private-{role}", {"tokens": 7, "model": "private"}

        def validate(candidate, remaining):
            score = {"private-explore": 4, "private-challenge": 2, "private-refine": 1}
            return score[candidate], "secret-validation"

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.jsonl"
            result = run_team(propose, validate, tokens=31, seconds=5, log_path=log)
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["best"], "private-refine")
            self.assertEqual(result["tokens"], 21)
            for role in ("explore", "challenge"):
                self.assertEqual(calls[role][:2], (None, 10))
            feedback, allowance, time_left = calls["refine"]
            self.assertEqual([r["score"] for r in feedback], [4, 2])
            self.assertEqual(feedback[0]["feedback"], "secret-validation")
            self.assertLessEqual(time_left, 5)
            self.assertEqual(allowance, 17)
            raw = log.read_text()
            self.assertNotIn("private", raw)
            self.assertNotIn("secret", raw)
            self.assertEqual(json.loads(raw.splitlines()[-1])["tokens"], 21)
            with self.assertRaises(FileExistsError):
                run_team(propose, validate, log_path=log)

    def test_reservation_overrun_not_sent_for_validation(self):
        def propose(role, feedback, limit, remaining):
            return role, 11 if role == "explore" else 2

        validate = Mock(return_value=(2, ""))
        result = run_team(propose, validate, tokens=30)
        self.assertEqual(result["trials"][0]["status"], "over_reservation")
        self.assertEqual(result["tokens"], 15)
        self.assertEqual(result["best"], "challenge")
        self.assertEqual(validate.call_count, 2)

    def test_aggregate_overrun_disqualifies_earlier_success(self):
        def propose(role, feedback, limit, remaining):
            return role, limit + int(role == "refine")

        result = run_team(propose, lambda *_: (2, ""), tokens=30)
        self.assertEqual(result["tokens"], 31)
        self.assertEqual(result["status"], "token_limit")
        self.assertIsNone(result["best"])

    def test_serial_overrun_or_missing_usage_stops_dispatch(self):
        for cost in (32, -1, None, True, {}, float("nan")):
            propose = Mock(return_value=("private", cost))
            validate = Mock()
            result = run_team(propose, validate, tokens=30, workers=1)
            self.assertEqual(propose.call_count, 1)
            validate.assert_not_called()
            self.assertEqual(result["tokens"], 32 if cost == 32 else None)
            self.assertIsNone(result["best"])

    def test_unknown_charges_cannot_be_reused(self):
        propose = Mock(side_effect=RuntimeError("sensitive"))
        result = run_team(propose, Mock())
        self.assertEqual(result["status"], "unmetered")
        self.assertEqual(propose.call_count, 2)
        self.assertIsNone(result["tokens"])
        self.assertNotIn("sensitive", str(result))

    def test_recovery_from_invalid_and_validation_error(self):
        def propose(role, feedback, limit, remaining):
            if (
                role == "refine"
                and feedback[0]["score"] is None
                and feedback[1]["score"] is None
            ):
                return "fixed", 1
            return role, 1

        def validate(candidate, remaining):
            if candidate == "explore":
                raise ValueError("secret")
            if candidate == "challenge":
                return float("nan"), "invalid"
            return 1, "ok"

        result = run_team(propose, validate, workers=1)
        self.assertEqual(result["best"], "fixed")
        self.assertEqual(result["tokens"], 3)

    def test_reject_late_result(self):
        release = threading.Event()

        def propose(*args):
            release.wait(2)
            return "late", 3

        validate = Mock()
        try:
            result = run_team(propose, validate, seconds=0.05)
            self.assertEqual(result["status"], "timeout")
            self.assertIsNone(result["best"])
            self.assertLess(result["seconds"], 1)
            validate.assert_not_called()
        finally:
            release.set()

    def test_refinement_cannot_mutate_incumbent(self):
        def propose(role, feedback, limit, remaining):
            if feedback:
                feedback[0]["candidate"]["value"] = "corrupted"
            return {"value": role}, 5

        result = run_team(propose, lambda *_: (1, ""))
        self.assertEqual(result["best"], {"value": "explore"})

    def test_refuse_unusable_budgets(self):
        for config in ({"tokens": 0}, {"seconds": float("inf")}, {"workers": 0}):
            with self.assertRaises(ValueError):
                run_team(Mock(), Mock(), **config)
