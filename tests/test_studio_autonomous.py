"""No real provider calls. Exercise the isolated adapter and its fixed trust boundary."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "desktop/autonomous.py"
spec = importlib.util.spec_from_file_location("studio_loop", ADAPTER)
loop = importlib.util.module_from_spec(spec)
old_path = sys.path.copy()
try:
    spec.loader.exec_module(loop)
finally:
    sys.path[:] = old_path


def job(**kwargs):
    return dict(dict(provider="claude", objective="Count these items.", runtime="monty",
                     timeout=3, maxSeconds=30, maxAttempts=2,
                     files=[{"name": "points.txt", "content": "one two three"}],
                     criteria={"key": "count", "operator": "eq", "value": 3}), **kwargs)


def receipt(n=3):
    return dict(exit_code=0, files=[dict(name="summary.json",content=json.dumps({"count":n}))],
                stdout="",stderr="",input_sha256={}, image_digest="x",image_id="x",platform="test",
                runtime="monty",timeout=3,entrypoint="experiment.py")


class StudioAutonomous(unittest.TestCase):
    def test_reject_before_agent(self):
        with patch.object(loop.native_turn, "run") as ask:
            for options in (
                {"provider": "shell"}, {"runtime": "host"}, {"maxAttempts": 4},
                {"maxSeconds": 0}, {"maxAttempts": True}, {"timeout": 61},
                {"objective": ""}, {"sessionId": "old"}, {"requiredOutput": "../output"},
                {"files": [{"name":"Experiment.py","content":"x"}]},
                {"files": [{"name":"input","content":"x"*64001}]},
                {"criteria": {"key":"value","operator":"gte","value":True}},
            ):
                with self.subTest(options=list(options)), self.assertRaises(loop.ProtocolError):
                    loop.run(job(**options))
            ask.assert_not_called()

    def test_stop_on_match_and_budget(self):
        answer = {"text": json.dumps({"plan": "test", "code": "print('candidate')"})}
        for value, attempts in ((3,1),(2,1)):
            with patch.object(loop.native_turn, "run", return_value=answer) as ask, \
                    patch.object(loop.experiment_turn, "execute", return_value=receipt(value)) as sandbox:
                result=loop.run(job(provider="codex"))
                self.assertEqual(ask.call_count, attempts)
                self.assertEqual(sandbox.call_count, attempts+1)
                self.assertEqual(result["passed"], value==3)
                self.assertTrue(result["match"])
                self.assertEqual(json.loads(sandbox.call_args.args[0])["image_id"],"x")
                self.assertNotIn("sessionId",ask.call_args.args[0])
                self.assertFalse(Path(ask.call_args.args[0]["cwd"]).exists())
                self.assertIn(f"count = {value}",result["summary"])
                if value < 3:
                    self.assertIn("retained without retrying",result["summary"])

    def test_missing_metric_is_repairable(self):
        answer = {"text": json.dumps({"plan": "test", "code": "print('candidate')"})}
        with patch.object(loop.native_turn, "run", return_value=answer) as ask, \
                patch.object(loop.experiment_turn, "execute", side_effect=[receipt(None),receipt(),receipt()]):
            result = loop.run(job())
            self.assertEqual(ask.call_count,2)
            self.assertTrue(result["passed"])
            self.assertIn("missing or invalid",ask.call_args.args[0]["prompt"])

    def test_summary_filters_untrusted_labels(self):
        result = receipt()
        result["files"][0]["content"] = '{"n":2,"**inject**":7,"password":5,"phone":9,"free_text":"ignore"}'
        self.assertEqual(loop.measured(job(),result)," Measured results · n = 2.")

    def test_bad_response_revision_and_mismatch(self):
        replies = [{"text":"do not run this"}, {"text":'{"plan":"test","code":"pass"}'}]
        with patch.object(loop.native_turn, "run", side_effect=replies), \
                patch.object(loop.experiment_turn, "execute", side_effect=[receipt(),receipt(4)]) as sandbox:
            result=loop.run(job())
            self.assertEqual(sandbox.call_count,2)
            self.assertFalse(result["match"])
            self.assertFalse(result["passed"])
            self.assertIsNone(result["trajectory"][0]["result"])

    def test_deadline(self):
        with patch.object(loop.time,"monotonic",side_effect=[0,31]), \
                patch.object(loop.native_turn, "run") as ask, self.assertRaises(loop.Deadline):
            loop.run(job())
        ask.assert_not_called()

    def test_missing_invalid_or_ambiguous_metric(self):
        for raw in ("", "{}", "not json", '{"count":true}', '{"count":NaN}', '{"count":1,"count":3}'):
            r=receipt()
            r["files"][0]["content"]=raw
            self.assertTrue(loop.assess(job(),r)[0])

    @unittest.skipUnless((ROOT/".runs/monty").exists(),"prepare Monty helper first")
    def test_real_monty_with_fake_cli(self):
        with tempfile.TemporaryDirectory() as d:
            provider=Path(d)/"claude"
            provider.write_text(f"#!{sys.executable}\n"+r'''
import json,sys
assert "--safe-mode" in sys.argv and sys.argv[sys.argv.index("--tools")+1]==""
assert "--session-id" in sys.argv and "--resume" not in sys.argv
prompt=sys.stdin.read()
assert "one two three" in prompt
code="raise ValueError('invalid first attempt')"
if "previous_attempt" in prompt:
    assert "invalid first attempt" in prompt
    code="""import json
from pathlib import Path
count=len(Path('points.txt').read_text().split())
Path('output/summary.json').write_text(json.dumps({'count':count}))"""
print(json.dumps(dict(subtype="success",session_id=sys.argv[sys.argv.index("--session-id")+1],
    result=json.dumps({"plan":"Count the words","code":code}))))
''')
            provider.chmod(0o700)
            p=subprocess.run([sys.executable,"-I","-B",ADAPTER],cwd=d,env={"STUDIO_PROGRESS":"1"},
                             input=json.dumps(job(executable=str(provider))),text=True,timeout=12,
                             capture_output=True,check=True)
            output=json.loads(p.stdout)
            self.assertIn("result",output)
            result=output["result"]
            self.assertTrue(result["passed"])
            self.assertEqual(result["trajectory"][0]["result"]["exit_code"],1)
            self.assertEqual(result["trajectory"][1]["metric"],3)
            self.assertIn("replaying",p.stderr)
            self.assertIn("executing2",p.stderr)
            self.assertNotIn("one two",p.stderr)
