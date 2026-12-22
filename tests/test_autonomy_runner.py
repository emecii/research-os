"""Local opt-in, runtime ceilings and model output framing for research loops."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

import node
import sandbox_run
import session_runner


class AutonomyRunnerTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(
            url="https://board.test",
            session=1,
            model="test",
            harness="codex",
            allow_autonomy=True,
            allow_experiments=True,
            watch_seconds=0,
            doctor=False,
            timeout=42,
            limit=1,
        )
        self.job = dict(
            autonomous=True,
            model="test",
            harness="codex",
            timeout=35,
            lease="private",
            prompt="approved inputs",
        )
        self.experiment = dict(
            autonomous=True,
            timeout=3,
            script="print(1)",
            inputs=[],
            image_digest=sandbox_run.IMAGE,
            lease="private",
        )
        self.post = Mock(return_value={"active": True})

    def test_cli_rejects_missing_experiment_consent_and_partial_flags(self):
        for flags in [["--allow-autonomy"], ["--allow-experiments", "--allow-auton"]]:
            with (
                patch("sys.argv", ["agent.pyz", "--session", "1", *flags]),
                redirect_stderr(io.StringIO()),
            ):
                with self.assertRaises(SystemExit) as exc:
                    node.main()
                self.assertEqual(exc.exception.code, 2)

    def test_both_polls_announce_only_explicit_consent(self):
        for enabled in [False, True]:
            self.args.allow_autonomy = enabled
            request = Mock(
                side_effect=[{"project": "local"}, {"job": None}, {"job": None}]
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual(session_runner.serve(self.args, request, None), 0)
            for request_call, action in zip(
                request.call_args_list[1:], ("experiment-poll", "poll")
            ):
                self.assertEqual(
                    request_call.args[1:],
                    ("sessions/1/" + action, {"autonomy": True} if enabled else {}),
                )

    @patch("session_runner.worker.invoke")
    @patch("sandbox_run.run_experiment")
    def test_neither_executor_runs_without_both_permissions(self, sandbox, invoke):
        for experiments, autonomy in [(True, False), (False, True), (False, False)]:
            self.args.allow_experiments = experiments
            self.args.allow_autonomy = autonomy
            session_runner.experiment_turn(self.args, self.experiment, self.post)
            self.assertIn("error", self.post.call_args.args[1])
            with self.assertRaises(ValueError):
                session_runner.run_turn(self.args, self.job, self.post)
        sandbox.assert_not_called()
        invoke.assert_not_called()

    @patch("sandbox_run.run_experiment")
    def test_shorter_sandbox_deadline_and_cancellation(self, sandbox):
        session_runner.experiment_turn(self.args, self.experiment, self.post)
        self.assertEqual(sandbox.call_args.kwargs["timeout"], 3)
        sandbox.reset_mock()
        for invalid in (0, True, 3.5, 21, None):
            session_runner.experiment_turn(
                self.args, dict(self.experiment, timeout=invalid), self.post
            )
        self.post.return_value = {"active": False}
        session_runner.experiment_turn(self.args, self.experiment, self.post)
        sandbox.assert_not_called()

    @patch("session_runner.worker.invoke")
    def test_model_timeout_fails_closed(self, invoke):
        for invalid in (0, True, 2.5, 181, None):
            with self.assertRaises(ValueError):
                session_runner.run_turn(
                    self.args, dict(self.job, timeout=invalid), self.post
                )
        invoke.assert_not_called()

    def test_only_final_provider_text_reaches_loop(self):
        answer = json.dumps(dict(action="run", summary="test", script="print('first')"))
        for harness in ("codex", "claude"):
            self.post.reset_mock()
            self.args.harness = harness

            def invoke(command, prompt, timeout, *, heartbeat, on_chunk):
                self.assertEqual(command[0], harness)
                self.assertEqual(timeout, 35)
                self.assertEqual(prompt, self.job["prompt"])
                heartbeat()
                if harness == "codex":
                    for index, text in enumerate(["private progress", answer]):
                        on_chunk(
                            (
                                json.dumps(
                                    dict(
                                        type="item.completed",
                                        item=dict(
                                            type="agent_message", id=index, text=text
                                        ),
                                    )
                                )
                                + "\n"
                            ).encode()
                        )
                else:
                    on_chunk(
                        (
                            json.dumps(
                                dict(type="result", subtype="success", result=answer)
                            )
                            + "\n"
                        ).encode()
                    )

            with (
                patch("session_runner.worker.invoke", side_effect=invoke),
                patch("session_runner.unpack", side_effect=AssertionError),
            ):
                session_runner.run_turn(
                    self.args, dict(self.job, harness=harness), self.post
                )
            self.post.assert_called_with(
                "finish", dict(lease="private", done=True, text=answer, files=[])
            )
            self.assertTrue(
                all(
                    call.args[1]["partial"] == ""
                    for call in self.post.call_args_list[:-1]
                )
            )
