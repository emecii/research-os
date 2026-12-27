"""Exercise the actual adapter boundary without a provider account or network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import runpy
import unittest

ADAPTER = Path(__file__).resolve().parents[1] / "desktop/native_turn.py"
class ReviewClock(unittest.TestCase):
    def test_review_budget(self):
        limit = runpy.run_path(str(ADAPTER))["review_timeout"]
        for n in (1, 90, 398, 600):
            self.assertEqual(limit({"reviewSeconds": n}), n)
        for n in (None, 0, 601, -1, True, "600", 2.5):
            self.assertEqual(limit({"reviewSeconds": n}), 300)
        for key in ("sessionId", "allowReads"):
            self.assertEqual(limit({"reviewSeconds": 600, key: True}), 300)


SID = "01937c20-0123-7000-8123-0123456789ab"
PROMPT = "Does the control improve? 测试 \\ \"; $(touch forbidden)"

# Fake providers inspect what a real CLI would receive. They deliberately
# include mismatched turns, commentary and diagnostics in their event streams.
FAKE = r'''
import json, os, sys
from pathlib import Path
cwd = Path.cwd()
flags = sys.argv[1:]
mode = os.environ["TEST_MODE"]
sid = os.environ["SID"]
assert not any("control improve" in a for a in flags)
assert cwd == Path(os.environ["WORKSPACE"])
def send(obj):
    print(json.dumps(obj),flush=True)
def option(name):
    return flags[flags.index(name)+1]
def read():
    return json.loads(sys.stdin.readline())
if Path(sys.argv[0]).name == "claude":
    assert "--safe-mode" in flags and "--strict-mcp-config" in flags
    assert option("--tools")=="" and option("--permission-mode")=="dontAsk"
    assert "--disable-slash-commands" in flags
    assert sys.stdin.read()==os.environ["PROMPT"]
    if os.environ.get("FAKE_REVIEW_DELAY") == "1":
        import time
        time.sleep(3)
    if "--resume" in flags:
        assert option("--resume")==sid
        assert "--session-id" not in flags
    else:
        assert mode=="new"
        sid=option("--session-id")
    send({"session_id":sid if mode!="wrong" else "00000000-0000-0000-0000-000000000000",
          "subtype":"success","result":"Claude ✓","is_error":mode=="error"})
    sys.exit(0)
assert flags[:2]==["app-server","--stdio"]
assert "hooks" in flags and "apps" in flags and "plugins" in flags
assert "mcp_servers.untrusted.enabled=false" in flags
assert ("shell_tool" in flags)==(mode!="read")
steps = ["initialize","initialized","config/read","thread/start" if mode=="new" else "thread/resume"]
if mode in ("busy", "fork"):
    steps.extend(["thread/fork","thread/resume"])
for method in [*steps, "turn/start"]:
    req=read()
    assert req["method"]==method
    params=req["params"]
    if method=="initialized": continue
    data={}
    if method=="config/read":
        data={"config":{"mcp_servers":{"untrusted":{"enabled":mode=="external"}}}}
    if method.startswith("thread/"):
        assert params["cwd"]==str(cwd)
        assert params["approvalPolicy"]=="never" and params["sandbox"]=="read-only"
        if mode=="new":
            assert not params["ephemeral"] and "threadId" not in params
        else:
            assert params["threadId"]==sid and params["excludeTurns"]
        if method=="thread/resume" and mode in ("busy","fork") and sid==os.environ["SID"]:
            send({"id":req["id"],"error":{"message":"thread already has an active writer"}})
            continue
        if method=="thread/fork":
            assert not params["ephemeral"]
            sid="11111111-0000-0000-0000-000000000000"
        if mode=="missing":
            send({"id":req["id"],"error":{"message":"SECRET sent by provider"}})
            continue
        data={"thread":{"id":sid if mode!="wrong" else "00000000-0000-0000-0000-000000000000"},
              "cwd":str(cwd) if mode!="workspace" else "/",
              "sandbox":{"type":"readOnly","networkAccess":mode=="network"},
              "approvalPolicy":"never" if mode!="approvals" else "on-request"}
    if method=="turn/start":
        (cwd/"started").touch()
        assert params["threadId"]==sid and params["cwd"]==str(cwd)
        assert params["input"][0]["text"]==os.environ["PROMPT"]
        assert params["sandboxPolicy"]=={"type":"readOnly","networkAccess":False}
        data={"turn":{"id":"current"}}
    send({"id":req["id"],"result":data})
send({"method":"item/commandExecution/requestApproval","id":100,"params":{}})
assert read()["error"]["code"]==-32601
for turn,thread,phase,text in [
    ("current",sid,"final_answer","Codex ✓"),
    ("other",sid,"final_answer","SECRET other turn"),
    ("current","another","final_answer","SECRET other thread"),
    ("current",sid,"commentary","SECRET progress")]:
    send({"method":"item/completed","params":{"threadId":thread,"turnId":turn,
          "item":{"type":"agentMessage","phase":phase,"text":text}}})
send({"method":"turn/completed","params":{"threadId":sid,"turn":{"id":"current",
      "status":"failed" if mode=="error" else "completed"}}})
'''


class TestNativeTurns(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.folder = self.home / "My workspace"
        self.folder.mkdir()
        (self.home / ".codex").mkdir()
        (self.home / ".codex/config.toml").write_text('[mcp_servers.untrusted]\ncommand="fixture"')
        for name in ("codex", "claude"):
            binary = self.home / name
            binary.write_text(f"#!{sys.executable}\n" + FAKE)
            binary.chmod(0o700)

    def turn(self, provider, mode="resume", **kwargs):
        request = {"provider":provider, "prompt":PROMPT, "cwd":str(self.folder),
                   "sessionId":None if mode == "new" else SID, **kwargs}
        env = dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.home / ".codex"),
                   PATH=str(self.home)+os.pathsep+os.environ["PATH"], WORKSPACE=str(self.folder),
                   SID=SID, PROMPT=PROMPT, TEST_MODE=mode)
        result = subprocess.run([sys.executable, "-I", "-B", ADAPTER], input=json.dumps(request),
                                capture_output=True, text=True, env=env, timeout=10)
        self.assertNotIn("SECRET", result.stdout + result.stderr)
        self.events = result.stderr.splitlines()
        self.assertFalse((self.folder / "forbidden").exists())
        response = json.loads(result.stdout)
        self.assertEqual(result.returncode == 0, "error" not in response)
        return response

    def test_short_review_stops_the_adapter_and_allows_a_new_review(self):
        from unittest.mock import patch
        with patch.dict(os.environ, FAKE_REVIEW_DELAY="1"):
            self.assertIn("timed out", self.turn("claude", "new", reviewSeconds=1)["error"])
        self.assertEqual(self.turn("claude", "new", reviewSeconds=600)["text"], "Claude ✓")

    def test_stage_pipe_is_opt_in_and_has_no_provider_content(self):
        from unittest.mock import patch
        with patch.dict(os.environ, STUDIO_PROGRESS="1"):
            self.turn("codex", "new")
            self.assertEqual(self.events, ["started", "opened", "sandbox", "accepted", "denied", "final", "commentary"])
        self.turn("codex", "new")
        self.assertFalse(self.events)

    def test_native_start_resume_and_permissions(self):
        for provider in ("codex", "claude"):
            for mode in ("new", "resume"):
                with self.subTest(provider=provider, mode=mode):
                    response = self.turn(provider, mode, executable=str(self.home / provider))
                    self.assertEqual(response.get("text"), provider.title() + " ✓", response)
                    self.assertEqual(response["provider"], provider)
                    self.assertTrue(response["sessionId"])
                    if mode == "resume":
                        self.assertEqual(response["sessionId"], SID)
        self.assertEqual(self.turn("codex", "read", allowReads=True)["text"], "Codex ✓")

    def test_active_writer_requires_explicit_branch(self):
        denied = self.turn("codex", "busy")
        self.assertIn("active writer", denied["error"])
        self.assertFalse((self.folder / "started").exists())
        branch = self.turn("codex", "fork", forkIfBusy=True)
        self.assertEqual(branch["forkedFrom"], SID)
        self.assertEqual(branch["sessionId"], "11111111-0000-0000-0000-000000000000")
        self.assertEqual(branch["text"], "Codex ✓")
        self.assertIn("error", self.turn("codex", "missing", forkIfBusy=True))

    def test_refuse_provider_or_policy_mismatch(self):
        for mode in ("external", "wrong", "missing", "network", "approvals", "workspace"):
            with self.subTest(mode=mode):
                self.assertIn("error", self.turn("codex", mode))
                self.assertFalse((self.folder / "started").exists())
        self.assertIn("error", self.turn("claude", "wrong"))
        for provider in ("claude", "codex"):
            self.assertIn("error", self.turn(provider, "error"))

    def test_fail_closed_on_invalid_input(self):
        for payload in ({"cwd":"."}, {"cwd":str(self.home / "missing")}, {"sessionId":"--last"},
                        {"sessionId":""}, {"prompt":""}, {"prompt":"q"*128001}, {"executable":"codex"}):
            self.assertIn("error", self.turn("codex", **payload))
        self.assertFalse((self.folder / "started").exists())
