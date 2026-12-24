"""One approved Studio experiment. Execute only in the selected, pinned runtime."""

import hashlib
import json
from pathlib import Path
import re
import signal
import sys

# The signed app unpacks the runner next to this file. In a source checkout,
# use the repository root. Never import a module from the experiment's cwd.
_here = Path(__file__).resolve().parent
_source = _here.name == "desktop" and (_here / "build.sh").is_file()
sys.path.insert(0, str(_here.parent if _source else _here))

import sandbox_run  # noqa: E402


MAX_REQUEST = 2_000_000


def interrupted(signum, frame):
    # Let worker.invoke and sandbox_run unwind their process/container guards.
    # A second signal must not interrupt the force-remove cleanup.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def execute(raw):
    if len(raw) > MAX_REQUEST:
        raise ValueError("Experiment request is too large.")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Invalid experiment request.") from None
    if (not isinstance(data, dict) or "files" not in data or
            data.keys() - {"files", "entrypoint", "timeout", "image_id", "runtime"}):
        raise ValueError("Expected experiment files and optional entrypoint, timeout and image_id.")
    runtime = data.get("runtime", "docker")
    if runtime not in ("docker", "monty", "science", "metal"):
        raise ValueError("Choose a supported local runtime.")
    image = data.get("image_id")
    if runtime in ("docker","science") and image is not None and (not isinstance(image, str) or not re.fullmatch("sha256:[0-9a-f]{64}", image)):
        raise ValueError("Expected the original Docker image ID for replay.")
    files = data["files"]
    entrypoint = data.get("entrypoint", "experiment.py")
    timeout = data.get("timeout", 20)
    # run_experiment validates names, content and limits before resolving Docker.
    # image_id is a replay assertion, never a replacement for the pinned image.
    runner = sandbox_run
    if runtime == "monty":
        sys.path.insert(0, str(_here))
        import monty_run
        runner = monty_run
    if runtime == "metal":
        sys.path.insert(0, str(_here))
        import compute_profiles
        result = compute_profiles.metal_experiment(files,entrypoint,timeout,image)
    elif runtime == "science":
        result = sandbox_run.run_experiment(files, entrypoint, timeout=timeout, image_id=image, science=True)
    else:
        result = runner.run_experiment(files, entrypoint, timeout=timeout, image_id=image)
    manifest = []
    for item in files:
        content = item["content"].encode()
        manifest.append(dict(name=item["name"], bytes=len(content), sha256=hashlib.sha256(content).hexdigest()))
    return dict(result, runtime=runtime, entrypoint=entrypoint, timeout=timeout, file_manifest=manifest,
                input_sha256={item["name"]: item["sha256"] for item in manifest})


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        receipt = {"result": execute(sys.stdin.buffer.read(MAX_REQUEST + 1))}
    except KeyboardInterrupt:
        receipt = {"error": "Experiment stopped."}
    except (UnicodeError, OSError, RecursionError):
        receipt = {"error": "Check the selected runtime and use UTF-8 text files."}
    except (ValueError, RuntimeError) as exc:
        receipt = {"error": str(exc)[:420]}
    except Exception:
        receipt = {"error": "Sandbox unavailable. No host execution fallback is permitted."}
    print(json.dumps(receipt, ensure_ascii=True))
