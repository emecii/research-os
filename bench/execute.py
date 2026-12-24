"""M4 runner. Only the two staged read-only files cross into the sandbox."""

import json
import os
import secrets
import selectors
import subprocess
import tempfile
import time
from pathlib import Path

import sandbox_run

_LIMITS = {"predictions.csv": 2 * 1024**2, "report.json": 64 * 1024}
_SHIM = r"""
import json, os, pathlib, stat, subprocess, sys, tempfile
P=pathlib.Path
cg=P('/sys/fs/cgroup')
quota, period=map(int,(cg/'cpu.max').read_text().split())
status=dict(row.split(':',1) for row in P('/proc/self/status').read_text().splitlines())
if not (os.getuid()==65534 and int(status['Seccomp'])==2 and int(status['NoNewPrivs'])==1
        and int(status['CapEff'],16)==0 and os.statvfs('/').f_flag & os.ST_RDONLY
        and os.statvfs('Train.csv').f_flag & os.ST_RDONLY and 0<quota<=2*period
        and 0<int((cg/'memory.max').read_text())<=4294967296
        and int((cg/'memory.swap.max').read_text())==0
        and 0<int((cg/'pids.max').read_text())<=64
        and not P('/proc/net/route').read_text().splitlines()[1:]):
    sys.exit("Missing CPU, memory, filesystem or network isolation")
def collect():
    with tempfile.TemporaryFile(dir='/tmp') as logs:
        p=subprocess.run([sys.executable,'-B','-s','-u','experiment.py'],
            env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/tmp','LANG':'C.UTF-8',
                 'TZ':'UTC','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1',
                 'MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1','PYTHONHASHSEED':'0'},
            stdin=subprocess.DEVNULL,stdout=logs,stderr=logs,timeout=int(sys.argv[1]))
        logs.seek(max(0,logs.tell()-3000))
        out={'code':p.returncode,'log':logs.read(3000).decode('utf8','replace'),'files':{}}
        if p.returncode:
            return out
    directory=os.open('output',os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
    for name,limit in json.loads(sys.argv[2]).items():
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        with os.fdopen(fd,'rb') as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError('Regular output required: '+name)
            raw=f.read(limit+1)
            if not 0<len(raw)<=limit:
                raise ValueError('Empty or oversized output: '+name)
            out['files'][name]=raw.decode()
    return out
try:
    print(json.dumps(collect(),ensure_ascii=False))
except subprocess.TimeoutExpired:
    print(json.dumps({'code':124,'log':'Experiment timeout'}))
except (OSError,ValueError) as exc:
    print(json.dumps({'code':1,'log':str(exc)}))
"""


def _invoke(docker, command, name, timeout):
    # Container output is untrusted even when framed by our own shim.
    with (
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as proc,
        selectors.DefaultSelector() as poll,
    ):
        deadline = time.monotonic() + timeout + 6
        data = bytearray()
        try:
            poll.register(proc.stdout, selectors.EVENT_READ)
            while True:
                if time.monotonic() >= deadline or not poll.select(
                    deadline - time.monotonic()
                ):
                    raise TimeoutError("Sandbox timeout")
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > 4_000_000:
                    raise ValueError("Excessive sandbox output")
            if proc.wait(timeout=max(0, deadline - time.monotonic())):
                raise RuntimeError(
                    data.decode(errors="replace")[-1000:] or "Docker run failed"
                )
            return json.loads(data)
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            subprocess.run(
                [*docker, "rm", "-f", name],
                timeout=5,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            raise


def _persist(data, dest):
    if not isinstance(data, dict) or data.keys() != _LIMITS.keys():
        raise ValueError("Expected output/predictions.csv and output/report.json")
    for key, limit in _LIMITS.items():
        value = data[key]
        if (
            not isinstance(value, str)
            or not 0 < len(value.encode()) <= limit
            or "\x00" in value
        ):
            raise ValueError(f"Invalid or oversized {key}")
    report = json.loads(data["report.json"])
    if not isinstance(report, dict) or not report:
        raise ValueError("Expected a nonempty JSON object in report.json")
    json.dumps(report, allow_nan=False)
    dest.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        raise ValueError("Invalid destination")
    for name in _LIMITS:
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as f:
            f.write(data[name].encode())
        os.replace(f.name, dest / name)


def execute(source: str, train_path, dest, timeout=60):
    """Run one immutable program. The caller supplies a trusted per-attempt destination."""
    start = time.monotonic()
    result = {"ok": False, "image_id": None}
    try:
        if type(timeout) is not int or not 1 <= timeout <= 1800:
            raise ValueError("Expected an integer timeout from 1 to 1800")
        if not isinstance(source, str) or not 0 < len(source.encode()) <= 256_000:
            raise ValueError("Invalid or oversized experiment")
        profile = sandbox_run.science_profile()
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
                timeout=5,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
        if not endpoint.startswith("unix:///"):
            raise RuntimeError("Require a local Docker socket")
        with tempfile.TemporaryDirectory() as tmp:
            docker = ["docker", "--host", endpoint, "--config", tmp]
            image, platform = sandbox_run._resolve(docker, None, profile["image_id"])
            result["image_id"] = image
            stage = Path(tmp).resolve() / "inputs"
            stage.mkdir()
            stage.chmod(0o755)
            (stage / "output").mkdir()
            with open(train_path, "rb") as f:
                train = f.read(4_000_001)
            if not 0 < len(train) <= 4_000_000:
                raise ValueError("Invalid training file size")
            for name, raw in (("Train.csv", train), ("experiment.py", source.encode())):
                (stage / name).write_bytes(raw)
                (stage / name).chmod(0o444)
            name = "research-bench-" + secrets.token_hex(12)
            flags = "rw,noexec,nosuid,nodev,size=32m,uid=65534,gid=65534,mode=0700"
            command = [
                *docker,
                "run",
                "--name",
                name,
                "--rm",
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
                "--memory=4g",
                "--memory-swap=4g",
                "--cpus=2",
                "--pids-limit=64",
                "--ulimit=nofile=128:128",
                "--ulimit=core=0:0",
                "--mount",
                f"type=bind,source={stage},target=/study,readonly",
                "--tmpfs=/tmp:" + flags,
                "--tmpfs=/study/output:" + flags,
                "--workdir=/study",
                "--entrypoint=/usr/local/bin/python",
                image,
                "-IBS",
                "-c",
                _SHIM,
                str(timeout),
                json.dumps(_LIMITS),
            ]
            payload = _invoke(docker, command, name, timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("log"), str):
            raise TypeError("Invalid sandbox response")
        result["feedback"] = payload["log"][-3000:]
        if payload.get("code") == 0:
            _persist(payload.get("files"), Path(dest))
            result["ok"] = True
        elif not result["feedback"]:
            result["feedback"] = "Experiment failed without diagnostics"
    except (
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        RecursionError,
        subprocess.SubprocessError,
    ) as exc:
        result["feedback"] = str(exc)[:1500]
    result["seconds"] = round(time.monotonic() - start, 4)
    return result
