"""Run via python -m unittest checks.bench_execute_test. Docker smoke tests opt in."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.execute import _persist, execute


class BenchExecuteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.train = self.root / "Train.csv"
        self.train.write_text("id,v1\nH1,2\n")
        self.dest = self.root / "artifacts"
        self.valid = {
            "predictions.csv": "id,F1\nH1,2\n",
            "report.json": '{"valid":true}',
        }

    def test_reject_invalid_artifacts_before_persisting(self):
        for payload in (
            None,
            {},
            {**self.valid, "../escape": "oops"},
            {**self.valid, "report.json": "invalid"},
            {**self.valid, "report.json": "[]"},
            {**self.valid, "predictions.csv": "x" * 2_097_153},
        ):
            with (
                self.subTest(payload_type=type(payload)),
                self.assertRaises(ValueError),
            ):
                _persist(payload, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertFalse((self.root / "escape").exists())

    def test_no_write_through_symlinks(self):
        self.dest.mkdir()
        (self.dest / "report.json").symlink_to(self.train)
        _persist(self.valid, self.dest)
        self.assertEqual(self.train.read_text(), "id,v1\nH1,2\n")
        self.assertEqual(
            (self.dest / "report.json").read_text(), self.valid["report.json"]
        )
        link = self.root / "linked"
        link.symlink_to(self.dest)
        with self.assertRaises(ValueError):
            _persist(self.valid, link)

    def test_reject_remote_engine_and_invalid_limits(self):
        with (
            patch("sandbox_run.science_profile", return_value={}),
            patch.dict(os.environ, {"DOCKER_HOST": "tcp://invalid"}),
        ):
            for timeout in [0, True, 1801, 60]:
                result = execute("print(1)", self.train, self.dest, timeout)
                self.assertFalse(result["ok"])
                self.assertTrue(result["feedback"])
        self.assertFalse(self.dest.exists())

    @unittest.skipUnless(
        os.getenv("BENCH_DOCKER_TEST") == "1", "requires local science image"
    )
    def test_readonly_inputs_and_reduced_permissions(self):
        (self.root / "Test.csv").write_text("H1,secret")
        result = execute(
            """
import os
from pathlib import Path
assert not Path('Test.csv').exists()
assert not Path('../Test.csv').exists()
assert os.getuid() == 65534
assert not Path('/proc/net/route').read_text().splitlines()[1:]
assert not any(p.parent.name != 'lo' and int(p.read_text(),16) & 1 for p in Path('/sys/class/net').glob('*/flags'))
assert Path('Train.csv').read_text() == 'id,v1\\nH1,2\\n'
try:
    Path('Train.csv').write_text('overwritten')
except OSError:
    pass
else:
    raise AssertionError('Training must be read-only')
Path('output/predictions.csv').write_text('id,F1\\nH1,2\\n')
Path('output/report.json').write_text('{"valid":true}')
""",
            self.train,
            self.dest,
        )
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["image_id"].startswith("sha256:"))
        self.assertEqual(
            (self.dest / "predictions.csv").read_text(), self.valid["predictions.csv"]
        )

    @unittest.skipUnless(
        os.getenv("BENCH_DOCKER_TEST") == "1", "requires local science image"
    )
    def test_output_symlink_and_timeout(self):
        for source in (
            "import os; os.symlink('/etc/passwd', 'output/predictions.csv')",
            "import time; time.sleep(30)",
        ):
            result = execute(source, self.train, self.dest, timeout=1)
            self.assertFalse(result["ok"], result)
            self.assertTrue(result["feedback"])
            self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
