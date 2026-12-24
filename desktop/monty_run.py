"""Restricted Monty CLI runner. No host Python, inherited env, or user-selected binary."""

import json
import os
from pathlib import Path
import platform
import re
import selectors
import subprocess
import tempfile
import time

import sandbox_run

IDENTITY = "monty:1.7.0"
HERE = Path(__file__).resolve().parent
BINARY = (HERE.parent / ".runs" if HERE.name == "desktop" else HERE.parents[1] / "Helpers") / "monty"


def _capture(command, workdir, timeout):
    deadline = time.monotonic() + timeout + 0.5
    with subprocess.Popen(command, cwd=workdir, env={"TZ": "UTC", "LANG": "C"},
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child, selectors.DefaultSelector() as events:
        try:
            streams = [bytearray(), bytearray()]
            for stream, buf in zip((child.stdout, child.stderr), streams):
                events.register(stream, selectors.EVENT_READ, buf)
            while events.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("Experiment timed out")
                for key, _ in events.select(remaining):
                    chunk = os.read(key.fd, 8192)
                    if not chunk:
                        events.unregister(key.fileobj)
                        continue
                    key.data.extend(chunk)
                    if len(key.data) > sandbox_run.MAX_LOG:
                        raise RuntimeError("Experiment exceeded 16,000 bytes per log")
            code = child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise RuntimeError("Experiment timed out") from None
        finally:
            if child.poll() is None:
                child.kill()
        stdout, stderr = [b.decode("utf-8", "replace") for b in streams]
        # CLI prints a timing and final expression on stderr, even for a successful script.
        stderr = re.sub(r"^[0-9.]+(?:ns|[µμ]s|ms|s) ❯ (?:error: )?", "", stderr)
        if "TimeoutError: feed time limit exceeded" in stderr:
            raise RuntimeError("Experiment timed out")
        if code not in (0, 1):
            raise RuntimeError("Monty stopped before returning a result.")
        return code, stdout, stderr if code else ""


def run_experiment(files, entrypoint, timeout, image_id):
    sandbox_run._validate(files)
    if not isinstance(entrypoint, str) or not entrypoint.endswith(".py") or not any(
        f["name"] == entrypoint and f["content"].strip() for f in files
    ):
        raise ValueError("Select a nonempty Python entrypoint in the input files")
    if type(timeout) is not int or not 1 <= timeout <= 60:
        raise ValueError("Expected a timeout from 1 to 60 seconds")
    if image_id is not None and image_id != IDENTITY:
        raise ValueError("Requested runtime does not match pinned Monty 1.7.0")
    if not BINARY.is_file() or not os.access(BINARY, os.X_OK):
        raise RuntimeError("Pinned Monty is unavailable. Reinstall Studio or prepare its Monty helper.")
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        inputs, outputs = Path(tmp) / "inputs", Path(tmp) / "outputs"
        inputs.mkdir()
        outputs.mkdir()
        for item in files:
            with (inputs / item["name"]).open("xb") as f:
                f.write(item["content"].encode())
        cmd = [
            BINARY, "--max-feed-duration", str(timeout), "--max-memory", "64MB",
            "--max-recursion-depth", "256", "--max-suspensions", "1000",
            "--max-total-sleep", str(timeout), "--cwd", "/job",
            "--mount", f"{inputs}::/job::ro",
            "--mount", f"{outputs}::/job/output::rw::{sandbox_run.MAX_OUTPUT}",
            f"./{entrypoint}",
        ]
        code, stdout, stderr = _capture(cmd, inputs, timeout)
        artifacts = []
        left = sandbox_run.MAX_OUTPUT
        for path in outputs.iterdir():
            if len(artifacts) == sandbox_run.MAX_ARTIFACTS or path.is_symlink() or not path.is_file():
                raise RuntimeError("Expected up to eight flat UTF-8 output files")
            with path.open("rb") as f:
                raw = f.read(left + 1)
            left -= len(raw)
            if left < 0:
                raise RuntimeError("Output exceeds 32,000 bytes")
            artifacts.append(dict(name=path.name, content=raw.decode()))
        artifacts.sort(key=lambda f: f["name"])
        receipt = sandbox_run._decode(json.dumps(
            dict(exit_code=code, stdout=stdout, stderr=stderr, files=artifacts)))
        return dict(receipt, image_id=IDENTITY, image_digest=IDENTITY,
                    platform=f"monty/{platform.machine()}", duration_ms=round((time.monotonic()-start)*1000))
