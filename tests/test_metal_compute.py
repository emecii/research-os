"""Host-side validation and live Apple Metal execution when the helper is built."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("studio_metal", ROOT / "desktop/metal_run.py")
metal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metal)
SAMPLE = dict(operation="subtract", a=[2960, 0, 0], b=[2948, 0, 0])


class MetalProtocol(unittest.TestCase):
    def test_reject_before_launch(self):
        bad = [
            dict(shader="ignored"), dict(operation="exec"), dict(operation=["add"]),
            dict(a=[]), dict(b=[0]), dict(a=[[1], 0, 0]), dict(b=[False, 0, 0]),
            dict(a=[float("nan"), 0, 0]), dict(a=[float("inf"), 0, 0]),
            dict(a=[10**1000, 0, 0]), dict(a=[0]*(metal.MAX_ELEMENTS+1)),
            dict(shape=[1,3,1]), dict(operation="matmul"),
            dict(operation="matmul", shape=[1,2,3]),
            dict(operation="matmul", shape=[1,513,1]),
            dict(operation="matmul", shape=[True,3,1]),
        ]
        with patch.object(metal.subprocess, "Popen") as launch:
            for fields in bad:
                with self.assertRaises(ValueError):
                    metal.compute(dict(SAMPLE, **fields), 5)
            for timeout in (0, -1, False, float("nan"), 61, "2"):
                with self.assertRaises(ValueError):
                    metal.compute(SAMPLE, timeout)
            launch.assert_not_called()

    def test_missing_helper_never_falls_back(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(metal, "BINARY", Path(folder)/"missing"):
            with self.assertRaisesRegex(RuntimeError, "helper unavailable"):
                metal.compute(SAMPLE, 2)


@unittest.skipUnless(sys.platform == "darwin" and metal.BINARY.is_file(), "Build the Metal helper on a Mac first")
class MetalHardware(unittest.TestCase):
    def test_vector_and_matrix_replay(self):
        for op,answer in [("add",[5908,0,0]),("subtract",[12,0,0]),("multiply",[8726080,0,0])]:
            receipt = metal.compute(dict(SAMPLE, operation=op), 8)
            self.assertEqual(receipt["output"], answer)
            self.assertEqual(receipt["precision"], "float32")
            self.assertTrue(receipt["device"])
        job = dict(operation="matmul", a=[1,1,1,-1], b=SAMPLE["a"]+SAMPLE["b"], shape=[2,2,3])
        first,second = (metal.compute(job, 8) for _ in range(2))
        self.assertEqual(first["output"], [5908,0,0,12,0,0])
        for key in ("output", "operation", "precision", "device", "runtime"):
            self.assertEqual(first[key], second[key])

    def test_partial_workgroup_matches_cpu(self):
        m,k,n = 19,33,17
        a = [(i % 17 - 5) / 8 for i in range(m*k)]
        b = [(i % 23 - 8) / 4 for i in range(k*n)]
        oracle = [sum(a[i*k+j]*b[j*n+col] for j in range(k)) for i in range(m) for col in range(n)]
        result = metal.compute(dict(operation="matmul", a=a, b=b, shape=[m,k,n]), 8)
        self.assertEqual(result["output"], oracle)

    def test_native_parser_does_not_trust_caller(self):
        for fields in [dict(shader="ignore"),dict(operation="matmul", shape=[1,3,512]),
                       dict(b=[0]), dict(a=[False,1,1]),dict(operation="shell")]:
            result = subprocess.run([metal.BINARY],input=json.dumps(dict(SAMPLE,**fields)),text=True,
                                    capture_output=True,check=False,timeout=5)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")

    def test_nonfinite_gpu_result_is_not_accepted(self):
        with self.assertRaisesRegex(RuntimeError, "non-finite"):
            metal.compute(dict(operation="multiply",a=[2e38],b=[4]), 8)

    def test_timeout(self):
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            metal.compute(SAMPLE, 0.000001)


if __name__ == "__main__":
    unittest.main()
