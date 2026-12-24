"""Exercise the actual Studio request formats, including paths into selected JSON."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
ENTRY=ROOT/"desktop"/"experiment_turn.py"


def execute(spec, image=None, data='{"one":[12,3],"two":[7,2]}'):
    files=[dict(name="operation.json",content=json.dumps(spec)),dict(name="input.json",content=data)]
    payload=dict(runtime="metal",entrypoint="operation.json",timeout=5,files=files)
    if image:
        payload["image_id"]=image
    proc=subprocess.run([sys.executable,"-IB",ENTRY],input=json.dumps(payload),
                        capture_output=True,text=True,check=True,timeout=12)
    return json.loads(proc.stdout)


def ref(name,idx):
    return dict(file="input.json",path=[name,idx])


@unittest.skipUnless((ROOT/".runs/metal-compute").exists(),"build Metal helper first")
class TestMetalReceipts(unittest.TestCase):
    def test_repeat_and_identity(self):
        job=dict(operation="subtract",a=[ref("one",0),ref("one",1)],b=[ref("two",0),ref("two",1)])
        first=execute(job)["result"]
        second=execute(job,first["image_id"])["result"]
        self.assertEqual(first["files"],second["files"])
        self.assertEqual(json.loads(first["files"][0]["content"])["output"],[5,1])
        self.assertEqual(first["input_sha256"],second["input_sha256"])
        self.assertEqual(first["runtime"],"metal")
        self.assertIn("error",execute(job,"metal:wrong"))

    def test_invalid_references_do_not_execute(self):
        for invalid in [dict(file="/tmp/unapproved",path=[]),ref("one",-1),ref("other",0),
                        ref("one",True),True,{},dict(file="input.json",path=["two"])]:
            with self.subTest(invalid=invalid):
                self.assertIn("error",execute(dict(operation="add",a=[invalid],b=[1])))
        self.assertIn("error",execute(dict(operation="add",a=[ref("one",0)],b=[1]),data='{"one":[1],"one":[2]}'))
        self.assertIn("error",execute(dict(operation="multiply",a=[0]*1501,b=[0]*1501)))
