"""Science profile validation and optional Docker integration tests."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sandbox_run as box
from scripts.setup_science import requirements

IMAGE = "sha256:" + "a" * 64


class ProfileTest(unittest.TestCase):
    def test_reject_user_controlled_selector(self):
        with self.assertRaises(ValueError):
            box.run_experiment([], science="myimage")
        with patch.object(
            box.subprocess, "check_output", return_value=IMAGE + " linux/arm64"
        ):
            with self.assertRaises(RuntimeError):
                box._resolve([], "untrusted", IMAGE)
            with self.assertRaises(RuntimeError):
                box._resolve([], None, "sha256:" + "b" * 64)
        command = box._command(["docker"], "temporary", "linux/arm64", IMAGE)
        self.assertIn("--network=none", command)
        self.assertIn("--memory=1024m", command)
        self.assertIn("--pull=never", command)
        self.assertNotIn("--mount", command)
        self.assertIn(IMAGE, command)

    def test_profile_permissions_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            data = {
                "base": box.IMAGE,
                "image_id": IMAGE,
                "packages": {"numpy": "2.2.6"},
                "wheels": {"numpy": "a" * 64},
            }
            with patch.object(box, "SCIENCE_FILE", path):
                with self.assertRaises(RuntimeError):
                    box.science_profile()
                path.write_text(json.dumps(data))
                path.chmod(0o600)
                self.assertEqual(box.science_profile(), data)
                path.chmod(0o622)
                with self.assertRaises(RuntimeError):
                    box.science_profile()
                path.chmod(0o600)
                for updates in [
                    {"image_id": "mutable:tag"},
                    {"base": IMAGE},
                    {"wheels": {}},
                    {"wheels": {"numpy": "bad"}},
                ]:
                    path.write_text(json.dumps({**data, **updates}))
                    with self.assertRaises(RuntimeError):
                        box.science_profile()

    def test_lock_requires_exact_named_wheels(self):
        extra = json.loads(
            (
                Path(__file__).parents[1] / "scripts/science-extra.example.json"
            ).read_text()
        )
        self.assertEqual(requirements("arm64", extra)["mpmath"][0], "1.3.0")
        self.assertNotEqual(
            requirements("arm64", {})["numpy"], requirements("amd64", {})["numpy"]
        )
        for name in ["numpy", "-e", "https://a", "../escape", "wheel?", "var/thing"]:
            with self.assertRaises(ValueError):
                requirements("arm64", {name: extra["mpmath"]})
        with self.assertRaises(ValueError):
            requirements(
                "arm64", {"mpmath": {"version": "latest", "sha256": "invalid"}}
            )


@unittest.skipUnless(
    os.getenv("RESEARCH_OS_SCIENCE_TEST") == "1", "Requires local scientific profile"
)
class ScienceIntegration(unittest.TestCase):
    def test_isolated_replay(self):
        code = """import numpy as np, pandas as pd
from scipy.stats import describe
from pathlib import Path
import os
assert not any(Path('/proc/net/route').read_text().splitlines()[1:])
assert int(Path('/sys/fs/cgroup/memory.max').read_text()) == 1024**3
assert os.getuid() == 65534
assert os.statvfs('/').f_flag & os.ST_RDONLY
xs = pd.Series(np.array([4., 8., 12.]))
Path('output/mean.txt').write_text(str(describe(xs).mean))"""
        files = [{"name": "experiment.py", "content": code}]
        first = box.run_experiment(files, science=True)
        self.assertEqual(first["exit_code"], 0, first["stderr"])
        self.assertEqual(first["files"][0]["content"], "8.0")
        self.assertIn("pandas", first["packages"])
        replay = box.run_experiment(files, science=True, image_id=first["image_id"])
        self.assertEqual(first["files"], replay["files"])
