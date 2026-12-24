import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench import providers, trial


class TrialTest(unittest.TestCase):
    def test_cached_accounting(self):
        rows = [
            {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 25,
                    "cached_input_tokens": 15,
                    "output_tokens": 7,
                },
            },
        ]
        self.assertEqual(
            providers.parse("\n".join(map(json.dumps, rows)), False)[1]["tokens"], 32
        )
        answer = {
            "usage": {
                "input_tokens": 5,
                "cache_creation_input_tokens": 5,
                "cache_read_input_tokens": 15,
                "output_tokens": 7,
            },
            "result": "ok",
            "modelUsage": {"example": {}},
        }
        self.assertEqual(providers.parse(json.dumps(answer), True)[1]["tokens"], 32)

    def test_refuse_tool_call(self):
        rows = [
            {"type": "item.completed", "item": {"type": "command_execution"}},
            {"type": "turn.completed", "usage": {}},
        ]
        with self.assertRaises(RuntimeError):
            providers.parse("\n".join(map(json.dumps, rows)), False)

    def test_over_budget_never_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "participant").mkdir()
            (root / "participant/research.md").write_text("test")
            (root / "judge").mkdir()
            (root / "judge/Test.csv").write_text("secret-canary")
            usage = {
                "tokens": 50001,
                "cached": 200,
                "output_tokens": 501,
                "model": "fake",
            }
            with patch("bench.trial.ask", return_value=("bad", usage)) as model:
                trial.launch(root, root / "out", "Codex", 1)
                self.assertEqual(model.call_count, 2)
                self.assertNotIn("secret-canary", str(model.call_args_list))
                row = json.loads((root / "out/row.json").read_text())
                self.assertEqual(row["tokens"], 100002)
                self.assertEqual(row["status"], "error")

    def test_missing_usage_is_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "participant").mkdir()
            (root / "participant/research.md").write_text("test")
            with patch("bench.trial.ask", side_effect=TimeoutError):
                trial.launch(root, root / "out", "Claude Code", 1)
                self.assertIsNone(
                    json.loads((root / "out/row.json").read_text())["tokens"]
                )
