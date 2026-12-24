"""Local Docker-only execution. Never interpret an experiment on the host."""

import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

import worker

# Official python:3.12-slim-bookworm multi-architecture manifest. Never accept
# an image supplied by a task and never implicitly contact a registry.
IMAGE = "python@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
MAX_LOG = 16_000
MAX_OUTPUT = 32_000
MAX_ARTIFACTS = 8

SCIENCE_FILE = Path.home() / "Library/Application Support/Research OS/science.json"


def science_profile():
    """Read only the operator-selected local lock. No task can supply its path."""
    try:
        info = SCIENCE_FILE.lstat()
        if not (SCIENCE_FILE.is_file() and not SCIENCE_FILE.is_symlink()
                and info.st_uid == os.getuid() and not info.st_mode & 0o022 and info.st_size <= 32768):
            raise ValueError
        profile = json.loads(SCIENCE_FILE.read_text(encoding="utf-8"))
        packages, wheels = profile["packages"], profile["wheels"]
        if not (profile["base"] == IMAGE and re.fullmatch(r"sha256:[0-9a-f]{64}", profile["image_id"])
                and isinstance(packages, dict) and 1 <= len(packages) <= 64
                and isinstance(wheels, dict) and packages.keys() == wheels.keys()
                and all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", name)
                        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+!-]{0,79}", version)
                        and re.fullmatch(r"[0-9a-f]{64}", wheels[name]) for name,version in packages.items())):
            raise ValueError
        return {"base": IMAGE, "image_id": profile["image_id"], "packages": packages, "wheels": wheels}
    except (OSError, KeyError, ValueError, TypeError, RecursionError) as exc:
        raise RuntimeError("Prepare scientific Python with python3 scripts/setup_science.py") from exc


# This program runs inside the container. The only input transport is stdin.
# Treat the entire response as untrusted, even though this shim frames it.
_SHIM = r"""
import json, os, pathlib, stat, subprocess, sys, tempfile

def isolated():
    # Some Docker installations warn and ignore unsupported resource flags.
    # Check the effective limits before even reading the experiment.
    try:
        cg = pathlib.Path('/sys/fs/cgroup')
        quota, period = map(int, (cg/'cpu.max').read_text().split())
        state = dict(line.split(':',1) for line in pathlib.Path('/proc/self/status').read_text().splitlines())
        return (
            os.getuid() == 65534 and os.statvfs('/').f_flag & os.ST_RDONLY
            and int(state['CapEff'], 16) == 0 and int(state['NoNewPrivs']) == 1
            and int(state['Seccomp']) == 2
            and 0 < quota <= period
            and 0 < int((cg/'memory.max').read_text()) <= int(sys.argv[1])
            and int((cg/'memory.swap.max').read_text()) == 0
            and 0 < int((cg/'pids.max').read_text()) <= 32
            and not pathlib.Path('/proc/net/route').read_text().splitlines()[1:]
        )
    except (OSError, KeyError, ValueError):
        return False

def collect():
    if not isolated():
        return {'error':'isolation'}
    job = json.load(sys.stdin)
    for item in job['files']:
        pathlib.Path(item['name']).write_bytes(item['content'].encode())
    os.mkdir('output')
    with tempfile.TemporaryFile(dir='/work') as out, tempfile.TemporaryFile(dir='/work') as err:
        p = subprocess.run([sys.executable, '-B', '-s', '-u', './' + job['entrypoint']],
              stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=job['timeout'],
              env={'LANG':'C.UTF-8', 'PATH':'/usr/local/bin:/usr/bin:/bin',
                   'OPENBLAS_NUM_THREADS':'1', 'OMP_NUM_THREADS':'1', 'MKL_NUM_THREADS':'1',
                   'NUMEXPR_NUM_THREADS':'1', 'PYTHONHASHSEED':'0', 'TZ':'UTC', 'HOME':'/work','TMPDIR':'/work'})
        result = {'exit_code':p.returncode, 'files':[]}
        for key, stream in [('stdout', out), ('stderr', err)]:
            stream.seek(0)
            raw = stream.read(job['max_log']+1)
            if len(raw) > job['max_log']:
                return {'error':'logs'}
            result[key] = raw.decode('utf-8', 'replace')
    left = job['max_output']
    directory = os.open('output', os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    names = os.listdir(directory)
    if len(names) > job['max_artifacts']:
        return {'error':'files'}
    for name in sorted(names):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd,'rb') as file:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return {'error':'files'}
            raw = file.read(left + 1)
        left -= len(raw)
        if left < 0:
            return {'error':'files'}
        result['files'].append({'name':name,'content':raw.decode()})
    return result

try:
    print(json.dumps(collect()))
except subprocess.TimeoutExpired:
    print('{"error":"timeout"}')
except (ValueError, OSError):
    print('{"error":"files"}')
"""


def _validate(files, outputs=False):
    if not isinstance(files, list) or len(files) > (MAX_ARTIFACTS if outputs else 20):
        raise ValueError("Too many files")
    names = set()
    total = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {"name", "content"}:
            raise ValueError("Expected name and content")
        name, content = item["name"], item["content"]
        if (
            not isinstance(name, str)
            or not name.isprintable()
            or len(name) > 180
            or len(name.encode()) > 255
            or name != name.strip()
            or name.casefold() in names | {".", "..", "output"}
            or any(c in name for c in "/\\:")
        ):
            raise ValueError("Expected unique flat file names, excluding output")
        names.add(name.casefold())
        if not isinstance(content, str) or "\x00" in content or len(content) > 64_000:
            raise ValueError("Expected text files")
        size = len(content.encode())
        total += size if outputs else len(content)
    if total > (MAX_OUTPUT if outputs else 128_000):
        raise ValueError("Files exceed experiment limits")


def _resolve(docker, image_id, source=IMAGE):
    try:
        metadata = subprocess.check_output(
            [
                *docker,
                "image",
                "inspect",
                "--format",
                "{{.Id}} {{.Os}}/{{.Architecture}}",
                source,
            ],
            timeout=8,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        local, platform = metadata.strip().split()
        if not re.fullmatch("sha256:[a-f0-9]{64}", local) or not re.fullmatch(
            "linux/[a-z0-9_]+", platform
        ):
            raise ValueError("Invalid image")
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        if source != IMAGE:
            raise RuntimeError("Start Docker and run python3 scripts/setup_science.py to prepare the local science image") from exc
        raise RuntimeError(
            f"Start Docker and prepare the sandbox with docker pull {IMAGE}"
        ) from exc
    if (source != IMAGE and local != source) or (image_id is not None and image_id != local):
        raise RuntimeError("Requested image does not match the pinned sandbox")
    return local, platform


def _command(docker, name, platform, source=IMAGE):
    memory = 256 if source == IMAGE else 1024
    return [
        *docker,
        "run",
        "--name",
        name,
        "--rm",
        "-i",
        "--pull=never",
        "--platform",
        platform,
        "--network=none",
        "--ipc=none",
        "--read-only",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--log-driver=none",
        f"--memory={memory}m",
        f"--memory-swap={memory}m",
        "--cpus=1",
        "--pids-limit=32",
        "--ulimit=nofile=64:64",
        "--ulimit=core=0:0",
        "--tmpfs=/work:rw,noexec,nosuid,nodev,size=16m,uid=65534,gid=65534,mode=0700",
        "--workdir=/work",
        "--entrypoint=/usr/local/bin/python",
        source,
        "-I",
        "-B",
        "-S",
        "-c",
        _SHIM,
        str(memory * 1024**2),
    ]


def _decode(raw):
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise TypeError("Expected sandbox result")
    if data.get("error") == "isolation":
        raise RuntimeError(
            "Docker requires cgroup v2 limits, seccomp and network isolation"
        )
    if data.get("error") == "timeout":
        raise RuntimeError("Experiment timed out")
    if data.get("error") == "logs":
        raise RuntimeError("Experiment exceeded 16,000 bytes per log")
    if data.get("error") == "files":
        raise RuntimeError(
            "Expected up to eight flat UTF-8 output files totaling 32,000 bytes"
        )
    if set(data) != {"exit_code", "files", "stdout", "stderr"}:
        raise ValueError("Invalid sandbox response")
    if type(data["exit_code"]) is not int or not -127 <= data["exit_code"] <= 255:
        raise ValueError("Invalid exit code")
    for key in ("stdout", "stderr"):
        log = data[key]
        if not isinstance(log, str) or len(log.encode()) > MAX_LOG or "\x00" in log:
            raise ValueError("Invalid experiment log")
    _validate(data["files"], outputs=True)
    for item in data["files"]:
        item["sha256"] = hashlib.sha256(item["content"].encode()).hexdigest()
    return data


def run_experiment(
    files, entrypoint="experiment.py", *, timeout=20, image_id=None, heartbeat=None, science=False
):
    """Run one reviewed Python file and return text artifacts plus provenance.

    The optional image_id is a replay assertion, never a Docker image selector.
    A normal nonzero experiment exit preserves logs and partial files.
    """
    _validate(files)
    if type(science) is not bool:
        raise ValueError("Expected a boolean scientific profile selector")
    profile = science_profile() if science else None
    source = profile["image_id"] if science else IMAGE
    if (
        not isinstance(entrypoint, str)
        or not entrypoint.endswith(".py")
        or not any(item["name"] == entrypoint for item in files)
    ):
        raise ValueError("Select a Python entrypoint in the input files")
    if type(timeout) is not int or not 1 <= timeout <= 60:
        raise ValueError("Expected a timeout from 1 to 60 seconds")
    try:
        endpoint = (
            os.getenv("DOCKER_HOST")
            or subprocess.check_output(
                [
                    "docker",
                    "context",
                    "inspect",
                    "--format",
                    "{{.Endpoints.docker.Host}}",
                ],
                text=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Install and start local Docker to run experiments") from exc
    if not endpoint.startswith("unix:///"):
        raise RuntimeError("Experiments require a local Docker Unix socket")
    # A fresh config prevents proxy credentials from entering the container.
    with tempfile.TemporaryDirectory() as config:
        docker = ["docker", "--host", endpoint, "--config", config]
        local, platform = _resolve(docker, image_id, source)
        name = "research-os-" + secrets.token_hex(16)
        payload = json.dumps(
            {
                "files": files,
                "entrypoint": entrypoint,
                "timeout": timeout,
                "max_log": MAX_LOG,
                "max_output": MAX_OUTPUT,
                "max_artifacts": MAX_ARTIFACTS,
            }
        )
        start = time.monotonic()
        try:
            raw = worker.invoke(
                _command(docker, name, platform, source),
                payload,
                timeout + 5,
                heartbeat=heartbeat,
            )
        except BaseException as exc:
            # A terminated Docker client can leave its container running.
            try:
                subprocess.run(
                    [*docker, "rm", "-f", name],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
            except (OSError, subprocess.SubprocessError):
                pass
            if isinstance(exc, subprocess.TimeoutExpired):
                raise RuntimeError("Experiment timed out") from exc  # noqa: TRY004
            if isinstance(
                exc, (RuntimeError, OSError, ValueError, subprocess.SubprocessError)
            ):
                raise RuntimeError(  # noqa: TRY004
                    "Sandbox failed or exceeded resource limits"
                ) from exc
            raise
        try:
            result = _decode(raw)
        except (TypeError, ValueError, RecursionError) as exc:
            raise RuntimeError("Invalid or oversized sandbox result") from exc
        return dict(
            result,
            image_id=local,
            image_digest=source,
            **({"science_profile": profile, "packages": profile["packages"]} if science else {}),
            platform=platform,
            duration_ms=round((time.monotonic() - start) * 1000),
        )
