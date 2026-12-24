"""ACP transport contract, failure boundaries, and local Copilot memory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from desktop import research_memory

ADAPTER = Path(__file__).resolve().parents[1] / "desktop/native_turn.py"

FAKE = r'''
import json, os, sys
from pathlib import Path
cwd=Path.cwd()
sid=os.environ["SESSION"]
mode=os.environ["MODE"]
assert sys.argv[1:3]==["--acp","--stdio"]
assert "--available-tools=" in sys.argv
assert "--disable-builtin-mcps" in sys.argv and "--no-custom-instructions" in sys.argv
assert "--deny-tool=shell,write,read,url" in sys.argv
assert os.environ["QUESTION"] not in " ".join(sys.argv)

def request(method):
    obj=json.loads(sys.stdin.readline())
    assert obj["jsonrpc"]=="2.0" and obj["method"]==method
    return obj["id"],obj["params"]

def send(**obj):
    print(json.dumps({"jsonrpc":"2.0",**obj}),flush=True)

def chunk(text,session=sid,kind="agent_message_chunk"):
    send(method="session/update",params={"sessionId":session,"update":{
        "sessionUpdate":kind,"content":{"type":"text","text":text}}})

i,p=request("initialize")
assert p["protocolVersion"]==1 and p["clientCapabilities"]=={}
send(id=i,result={"protocolVersion":1,"agentCapabilities":{"loadSession":mode!="unsupported"}})
i,p=request("session/new" if mode=="new" else "session/load")
assert p["cwd"]==str(cwd) and p["mcpServers"]==[]
if mode=="new":
    assert "sessionId" not in p
    send(id=i,result={"sessionId":sid})
else:
    assert p["sessionId"]==sid
    chunk("PRIVATE HISTORY")
    if mode=="auth":
        send(id=i,error={"code":-32000,"message":"PRIVATE ERROR"})
        sys.exit()
    send(id=i,result={} if mode!="mismatch" else {"sessionId":"unrelated"})
i,p=request("session/prompt")
assert p=={"sessionId":sid,"prompt":[{"type":"text","text":os.environ["QUESTION"]}]}
(cwd/"started").touch()
send(id=101,method="session/request_permission",params={"sessionId":sid,"options":[{"kind":"allow_once"}]})
assert json.loads(sys.stdin.readline())["result"]["outcome"]=={"outcome":"cancelled"}
send(id=102,method="fs/read_text_file",params={"path":"/unused"})
assert json.loads(sys.stdin.readline())["error"]["code"]==-32601
chunk("PRIVATE OTHER","unrelated")
chunk("PRIVATE THOUGHT",kind="agent_thought_chunk")
chunk("A result ")
chunk("✓")
send(id=i,result={"stopReason":"cancelled" if mode=="incomplete" else "end_turn"})
'''


class TestACP(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name).resolve()
        self.sid = str(uuid4())
        self.cli = self.cwd / "copilot"
        self.cli.write_text(f"#!{sys.executable}\n" + FAKE)
        self.cli.chmod(0o700)

    def turn(self, mode, prompt="Evaluate amberbird. 测试"):
        req = {"provider": "copilot", "prompt": prompt, "cwd": str(self.cwd),
               "executable": str(self.cli), "sessionId": self.sid if mode != "new" else None}
        run = subprocess.run([sys.executable, "-I", "-B", ADAPTER], input=json.dumps(req),
                             text=True, capture_output=True, timeout=8,
                             env=dict(os.environ, SESSION=self.sid, MODE=mode, QUESTION=prompt))
        self.assertNotIn("PRIVATE", run.stdout + run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(run.returncode == 0, "error" not in result)
        return result

    def test_new_and_reload(self):
        for mode in ("new", "resume"):
            with self.subTest(mode=mode):
                self.assertEqual(self.turn(mode), {"provider":"copilot","sessionId":self.sid,"text":"A result ✓"})

    def test_failed_resume_does_not_start_a_conversation(self):
        for mode, expected in (("auth","copilot login"),("unsupported","reload"),("mismatch","different")):
            with self.subTest(mode=mode):
                self.assertIn(expected, self.turn(mode)["error"])
                self.assertFalse((self.cwd / "started").exists())
        self.assertIn("slash command",self.turn("new"," /rename demo")["error"])
        self.assertIn("partial",self.turn("incomplete")["error"])

    def test_copilot_checkpoint_uses_only_visible_notebook_turns(self):
        req = {"provider":"copilot","sessionId":self.sid,"cwd":str(self.cwd),"question":"amberbird",
               "messages":[{"role":"user","text":"Objective: evaluate amberbird."},
                           {"role":"assistant","text":"Result: 5/7. Private note: PRIVATE"}]}
        result = research_memory.prepare(req)
        self.assertEqual(result["messageCount"],2)
        self.assertEqual(result["evidence"],[])
        self.assertEqual(result["history"][0]["index"],1)
        self.assertIn("5/7", result["prompt"])
        self.assertNotIn("PRIVATE",result["prompt"])
        for override in ({"messages":[{"role":"note","text":"local only"}]},
                         {"messages":[]},{"path":"/tmp/forbidden"},{"ancestorId":str(uuid4())}):
            with self.assertRaises(ValueError):
                research_memory.prepare({**req,**override})
