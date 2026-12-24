"""Opt-in, two-machine review of the Bank aggregate fixture.

Run from the repository on the Mac. Requires Node, pinned SSH host keys, a
Linux x86_64 Research OS checkout with its server venv and the Mac Claude CLI.
The Linux process runs as nobody, starts an isolated loopback lab in a temporary
directory, and downloads the hash-pinned Monty CLI there for one session.
The one Claude request stays on the Mac. Only selected aggregate data travels.
"""

import argparse
import hashlib
import json
import os
import shlex
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from contributor import request
from worker import invoke, provider_command

REMOTE = r"""
import hashlib, io, json, os, platform, signal, subprocess, sys, tempfile, threading, zipfile
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from server import make_server
from lab_access import issue
from contributor import request


def say(**kw):
    print(json.dumps(kw), flush=True)


def stop(*_):
    raise TimeoutError("Isolated lab timeout")


os.umask(0o077)
signal.signal(signal.SIGALRM, stop)
signal.alarm(300)
with tempfile.TemporaryDirectory(prefix="research-review-") as tmp:
    root = Path(tmp)
    db = str(root / "isolated.db")
    with make_server(0, db, True) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        origin = "http://127.0.0.1:" + str(srv.server_port)
        lead = issue(db, "review", "Local lead", "lead", 1)
        peer = issue(db, "review", "Remote contributor", "researcher", 1)

        def api(op, task=None, **kw):
            if task:
                kw.update(revision=task["revision"], requestId=str(uuid4()))
            return request(origin, peer, op, task["id"] if task else None, kw or None)

        say(port=srv.server_port, lead=lead, member=api("list")["me"]["id"])
        control = json.loads(input())
        job = next(t for t in api("list")["tasks"] if t["id"] == control["id"])
        assert job["status"] == "open" and job["provider"] == "claude"
        job = api("claim", job, provider="claude")
        pkg = json.loads(job["context"])
        assert pkg["format"] == "research-os/live-review-v1"
        assert hashlib.sha256(job["context"].encode()).hexdigest() == control["digest"]
        job = api("progress", job, message="Claimed on Linux. Checking input and output digests.")
        # Worker code comes only from the operator's local checkout over pinned SSH.
        (root / "monty_run.py").write_text(control["runner"])
        sys.path.insert(0, tmp)
        import monty_run

        url = "https://files.pythonhosted.org/packages/fa/b7/220a5bdc710f76ada52396bcb04f75d92a53f8f1cf0d15bfae38ed67128f/pydantic_monty_runtime-1.7.0-py3-none-manylinux_2_28_x86_64.whl"
        with urlopen(url, timeout=30) as res:
            wheel = res.read(24000000)
        if (
            hashlib.sha256(wheel).hexdigest()
            != "e7636925b62abb56d411ca49c9be243858e2725c70658d8bd8bd87414901024a"
        ):
            raise RuntimeError("Unexpected runtime build")
        monty_run.BINARY = root / "monty"
        with zipfile.ZipFile(io.BytesIO(wheel)) as z:
            monty_run.BINARY.write_bytes(z.read("pydantic_monty_runtime-1.7.0.data/scripts/monty"))
        monty_run.BINARY.chmod(0o700)
        assert (
            subprocess.check_output([monty_run.BINARY, "--version"], text=True).strip()
            == "monty-runtime 1.7.0"
        )
        files = pkg["files"]
        expected = pkg["expected"]
        assert {
            f["name"]: hashlib.sha256(f["content"].encode()).hexdigest() for f in files
        } == expected["input_sha256"]
        data = json.loads(next(f["content"] for f in files if f["name"] == "summary.json"))
        k, v = data["K"], data["K+V"]
        independent = dict(
            total_generated=k["generated"] + v["generated"],
            saved_tokens=k["generated"] - v["generated"],
            repair_delta=v["within"] - k["within"],
            clean_exits=k["clean_exits"] + v["clean_exits"],
        )
        first = None
        for _ in range(2):
            run = monty_run.run_experiment(
                files, pkg["entrypoint"], min(20, pkg["timeout"]), monty_run.IDENTITY
            )
            assert run["exit_code"] == 0
            artifacts = {f["name"]: f["sha256"] for f in run["files"]}
            assert artifacts == {f["name"]: f["sha256"] for f in expected["files"]}
            assert first is None or all(
                run[k] == first[k] for k in ("stdout", "stderr", "exit_code", "files", "image_id")
            )
            first = run
            actual = json.loads(
                next(f["content"] for f in run["files"] if f["name"] == "result.json")
            )
            assert all(
                type(actual[k]) in (int, float) and actual[k] == value
                for k, value in independent.items()
            )
        job = api(
            "progress",
            job,
            message="Two independent Linux sandbox runs matched. Requesting a read-only review.",
        )
        say(
            system=platform.system(),
            runtime=run["image_id"],
            architecture=platform.machine(),
            independent=independent,
            artifacts=artifacts,
            step="review",
        )
        result = json.loads(input())
        assert result["provider"] == "claude"
        evidence = json.dumps(
            dict(
                runtime=run["image_id"],
                system=platform.system(),
                runs=2,
                artifacts=artifacts,
                independent=independent,
            ),
            sort_keys=True,
        )
        job = api("submit", job, findings=result["review"], evidence=evidence, artifacts=[])
        say(status=job["status"], digest=job["submissions"][-1]["sha256"])
        assert json.loads(input())["done"] is True
        assert api("list")["tasks"][0]["status"] == "accepted"
        srv.shutdown()
say(cleaned=not root.exists())
"""


def safe_read(proc):
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("The SSH worker exited without a complete reply.")
    return json.loads(line)


def write(proc, data):
    proc.stdin.write(json.dumps(data) + "\n")
    proc.stdin.flush()


@contextmanager
def tunnel(ssh, remote_port):
    # Match the loopback server Host header through the tunnel.
    port = remote_port
    with subprocess.Popen(
        ssh[:-1]
        + [
            "-N",
            "-o",
            "ExitOnForwardFailure=yes",
            "-L",
            f"127.0.0.1:{port}:127.0.0.1:{remote_port}",
            ssh[-1],
        ]
    ) as proc:
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Failed to establish the loopback tunnel")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Tunnel not ready")
            yield f"http://127.0.0.1:{port}"
        finally:
            proc.terminate()


def package(path, script_sha256):
    record = json.loads(path.read_text())["result"]
    assert record["passed"] and record["match"] and record["provider"] == "codex"
    snapshot = record["snapshot"]
    assert sorted(f["name"] for f in snapshot["files"]) == [
        "experiment.py",
        "summary.json",
    ]
    script = next(
        f["content"] for f in snapshot["files"] if f["name"] == "experiment.py"
    )
    if hashlib.sha256(script.encode()).hexdigest() != script_sha256:
        raise ValueError(
            "The reviewed script changed. Review the code before dispatch."
        )
    data = json.loads(
        next(f["content"] for f in snapshot["files"] if f["name"] == "summary.json")
    )
    assert data == {
        arm: {
            "clean_exits": 0,
            "correct_reads": 0,
            "first": 0,
            "generated": count,
            "revised": 0,
            "within": 0,
        }
        for arm, count in [("K", 2960), ("K+V", 2948)]
    }
    assert [f["name"] for f in record["result"]["files"]] == ["result.json"]
    assert not record["result"]["stderr"] and not record["result"]["stdout"]
    assert json.loads(record["result"]["files"][0]["content"]) == {
        "total_generated": 5908,
        "saved_tokens": 12,
        "repair_delta": 0,
        "clean_exits": 0,
    }
    js = """global.window={};require('./desktop/offline/evidence.js');require('./desktop/offline/live-review.js');
    process.stdout.write(window.studioReviewContext(JSON.parse(require('fs').readFileSync(0,'utf8'))));"""
    selected = {
        "snapshot": snapshot,
        "result": record["result"],
        "name": "Bank aggregate audit",
    }
    context = subprocess.check_output(
        ["node", "-e", js], text=True, input=json.dumps(selected), cwd=ROOT
    )
    if any(
        s in context
        for s in [
            "/Users/",
            "/Volumes/",
            "ros_",
            "Bearer ",
            "https://",
            "trajectory",
            "prompt_sha256",
        ]
    ):
        raise ValueError("Unexpected fields in aggregate-only transfer")
    return context, data


def exercise(proc, ssh, context, data, live):
    hello = safe_read(proc)
    with tunnel(ssh, hello["port"]) as origin:

        def lead(op, ident=None, body=None):
            return request(origin, hello["lead"], op, ident, body)

        ident = str(uuid4())
        task = {
            "id": ident,
            "title": "Review · Bank aggregate audit",
            "description": "Check the development counts and explain the limits of this comparison.",
            "criteria": [
                "Reproduce the supplied script in a fresh sandbox.",
                "Report discrepancies, limitations and artifact hashes.",
            ],
            "context": context,
            "assignee": hello["member"],
            "target": "member",
            "provider": "claude",
            "budget": 5,
            "dependsOn": [],
        }
        posted = lead("create", body={"tasks": [task]})["tasks"][0]
        assert posted["status"] == "open" and posted["creator"] != hello["member"]
        write(
            proc,
            {
                "id": ident,
                "digest": hashlib.sha256(context.encode()).hexdigest(),
                "runner": (ROOT / "desktop/monty_run.py").read_text(),
            },
        )
        receipt = safe_read(proc)
        assert receipt["system"] == "Linux" and receipt["runtime"] == "monty:1.7.0"
        assert receipt["independent"] == {
            "total_generated": 5908,
            "saved_tokens": 12,
            "repair_delta": 0,
            "clean_exits": 0,
        }
        assert receipt["artifacts"] == {
            f["name"]: f["sha256"] for f in json.loads(context)["expected"]["files"]
        }
        progress = lead("show", ident)
        assert progress["status"] == "running" and progress["owner"] == hello["member"]
        print(
            "Remote Linux claimed and reproduced the Mac output twice. Numeric checks passed.",
            flush=True,
        )
        if live:
            prompt = (
                "Review this development-only aggregate result in 120 words or fewer. "
                "K self-review vs K+V execution feedback, five paired saved states from two "
                "incidents, no held-out data. Each arm has ten attempts. No tools or file access. "
                "Independently recompute total generated tokens, K minus K+V tokens, the "
                "difference in within-budget repairs and total clean exits. State each arm's "
                "repair count as a fraction of five, limitations and one next check. Use plain "
                "digits without thousands separators. Do not claim to have rerun an experiment. "
                "The Linux contributor matched artifact hashes in two scoring runs. "
                "Input aggregates: " + json.dumps(data, sort_keys=True)
            )
            review = invoke(provider_command("claude", "sonnet"), prompt, 150).strip()
            if not all(
                term in review.replace(",", "") for term in ["5908", "12", "0/5"]
            ):
                raise ValueError(
                    "Claude review needs human inspection. No result was accepted."
                )
        else:
            review = "Transport-only check. No provider call."
        write(proc, {"provider": "claude", "review": review})
        submission = safe_read(proc)
        returned = lead("show", ident)
        assert returned["status"] == submission["status"] == "review"
        assert (
            returned["findings"] == review
            and returned["submissions"][-1]["sha256"] == submission["digest"]
        )
        assert json.loads(returned["evidence"])["artifacts"] == receipt["artifacts"]
        final = lead(
            "accept",
            ident,
            {
                "revision": returned["revision"],
                "requestId": str(uuid4()),
                "message": "Test receipt accepted for transport integrity and arithmetic only.",
            },
        )
        assert final["status"] == "accepted"
        write(proc, {"done": True})
        assert safe_read(proc)["cleaned"]
    return {
        "liveClaude": live,
        "review": review,
        "receipt": receipt,
        "events": [e["action"] for e in final["events"]],
        "submission_sha256": submission["digest"],
        "status": final["status"],
        "temporaryLabRemoved": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--host", required=True)
    parser.add_argument(
        "--reviewed-script-sha256",
        required=True,
        help="SHA-256 of the reviewed experiment.py to permit for dispatch",
    )
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--live-claude", action="store_true")
    args = parser.parse_args()
    if args.host.startswith("-") or args.out.exists():
        parser.error("Choose a valid SSH host and a new receipt path")
    os.umask(0o077)
    context, data = package(args.record, args.reviewed_script_sha256)
    ssh = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UserKnownHostsFile=" + str(args.known_hosts.resolve()),
        args.host,
    ]
    remote_cmd = (
        "cd /opt/research && runuser -u nobody -- /opt/ros-env/bin/python -B -u -c "
        + shlex.quote(REMOTE)
    )
    with subprocess.Popen(
        ssh + [remote_cmd], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            report = exercise(proc, ssh, context, data, args.live_claude)
        finally:
            proc.stdin.close()
    if proc.returncode:
        raise RuntimeError("Remote worker did not exit cleanly")
    with args.out.open("x") as f:
        json.dump(report, f, indent=2)
    print("Review returned. Temporary lab removed. Private receipt saved.", flush=True)
