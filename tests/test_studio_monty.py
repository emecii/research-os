"""Exercise the real standalone Monty helper prepared by desktop/bundle_monty.py."""

from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "desktop/experiment_turn.py"


def request(script, **options):
    files = [dict(name="experiment.py", content=script), dict(name="data", content="21")]
    job = {"runtime": "monty", "timeout": 2, "files": files, **options}
    with tempfile.TemporaryDirectory() as tmp:
        response = subprocess.run([sys.executable, "-IB", ADAPTER], cwd=tmp, env={"PATH": ""},
                                  text=True, input=json.dumps(job), capture_output=True, check=True, timeout=8)
        return json.loads(response.stdout)


class MontyGuards(unittest.TestCase):
    def test_reject_unpinned_or_invalid_runtime(self):
        for options in ({"image_id": "monty:0"}, {"timeout": False}, {"runtime": "host"},
                        {"entrypoint": "../outside.py"}, {"runtime": "docker", "image_id": "monty:1.7.0"}):
            self.assertIn("error", request("print('no')", **options))


@unittest.skipUnless((ROOT / ".runs/monty").is_file(), "prepare the pinned macOS helper first")
class MontyExecution(unittest.TestCase):
    def test_exact_replay(self):
        script = ('from pathlib import Path\nprint("report")\n'
                  'Path("output/value").write_text(str(2 * int(Path("data").read_text())))')
        first = request(script)["result"]
        self.assertEqual(first["runtime"], "monty")
        self.assertEqual(first["exit_code"], 0)
        self.assertEqual(first["stdout"], "report\n")
        self.assertEqual(first["image_id"], "monty:1.7.0")
        self.assertEqual(first["files"], [dict(name="value", content="42", sha256=hashlib.sha256(b"42").hexdigest())])
        replay = request(script, image_id=first["image_id"])["result"]
        for receipt in (first, replay):
            receipt.pop("duration_ms")
        self.assertEqual(first, replay)

    def test_replayable_failures_and_permissions(self):
        for script in ("import pandas", "from pathlib import Path; Path('/etc/hosts').read_text()",
                       "from pathlib import Path; Path('data').write_text('x')",
                       "from pathlib import Path; Path('output/huge').write_text('x'*33000)"):
            receipt = request(script)["result"]
            self.assertNotEqual(receipt["exit_code"], 0)
            self.assertTrue(receipt["stderr"])
            self.assertEqual(receipt["stderr"], request(script)["result"]["stderr"])
            self.assertNotIn("❯", receipt["stderr"])

    def test_limits(self):
        self.assertIn("timed out", request("while True: pass", timeout=1)["error"])
        self.assertIn("16,000", request("print('a'*20000)")["error"])
        script = "from pathlib import Path\nfor i in range(9): Path('output/'+str(i)).write_text('a')"
        self.assertIn("eight", request(script)["error"])
