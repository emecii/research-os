"""Validate numeric inputs for Studio's signed Apple GPU helper. No shader input."""

import json
import math
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BINARY = (HERE.parent / ".runs" if HERE.name == "desktop" else HERE.parents[1] / "Helpers") / "metal-compute"
IDENTITY = "metal:1"
MAX_ELEMENTS = 262144
MAX_BYTES = 16 * 1024 * 1024
MAX_FLOAT = 3.4028234663852886e38


def _number(value):
    return type(value) in (float, int) and -MAX_FLOAT <= value <= MAX_FLOAT


def _length(payload):
    if type(payload) is not dict or payload.get("operation") not in ("add", "subtract", "multiply", "matmul"):
        raise ValueError("Choose add, subtract, multiply or matmul.")
    matrix = payload["operation"] == "matmul"
    if set(payload) != ({"operation", "a", "b", "shape"} if matrix else {"operation", "a", "b"}):
        raise ValueError("Unexpected Metal request fields.")
    a, b = payload["a"], payload["b"]
    for vector in (a, b):
        if type(vector) is not list or not 1 <= len(vector) <= MAX_ELEMENTS or not all(map(_number, vector)):
            raise ValueError("Use flat arrays of 1–262144 finite float32 values.")
    if not matrix:
        if len(a) != len(b):
            raise ValueError("The two vectors must have equal lengths.")
        return len(a)
    shape = payload["shape"]
    if type(shape) is not list or len(shape) != 3 or any(type(x) is not int or not 1 <= x <= 512 for x in shape):
        raise ValueError("Use shape [m, k, n] with dimensions from 1 to 512.")
    m, k, n = shape
    if len(a) != m*k or len(b) != k*n:
        raise ValueError("Expected row-major matrices of shape [m, k] and [k, n].")
    return m*n


def compute(payload, timeout):
    """Run one fixed kernel on the default Metal device or fail closed."""
    length = _length(payload)
    if type(timeout) not in (int, float) or not 0 < timeout <= 60:
        raise ValueError("Use a positive Metal timeout of at most 60 seconds.")
    if not BINARY.is_file() or not os.access(BINARY, os.X_OK):
        raise RuntimeError("Metal helper unavailable. Install the latest Mac build.")
    source = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
    if len(source) > MAX_BYTES:
        raise ValueError("Metal request exceeds 16 MiB.")
    try:
        # Popen's context manager ensures a cancellation cannot orphan a helper.
        with subprocess.Popen([BINARY], cwd=BINARY.parent, env={"LANG": "C", "TZ": "UTC"},
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                out, err = child.communicate(source, timeout=timeout)
            finally:
                if child.poll() is None:
                    child.kill()
    except subprocess.TimeoutExpired:
        raise RuntimeError("Metal experiment timed out.") from None
    except OSError:
        raise RuntimeError("Cannot start the installed Metal helper.") from None
    if child.returncode:
        reason = err.decode("utf-8", "replace").strip().splitlines()
        message = reason[-1] if reason and reason[-1].startswith(("Metal ", "Expected bounded ")) else "Metal dispatch failed."
        raise RuntimeError(message[:180])
    if len(out) > MAX_BYTES:
        raise RuntimeError("Oversized Metal receipt.")
    try:
        result = json.loads(out)
        valid = (result["runtime"] == IDENTITY and result["operation"] == payload["operation"]
                 and result["precision"] == "float32" and type(result["device"]) is str and result["device"]
                 and type(result["output"]) is list and len(result["output"]) == length
                 and all(map(_number, result["output"]))
                 and all(type(result[k]) in (int, float) and math.isfinite(result[k]) and result[k] >= 0
                         for k in ("elapsed", "gpu_ms")))
    except (KeyError, ValueError, TypeError, RecursionError):
        valid = False
    if not valid:
        raise RuntimeError("Invalid Metal receipt.")
    return result
