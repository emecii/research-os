"""Serve a bounded number of Research OS objective stages on this computer."""

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import warnings
from contextvars import ContextVar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from fleet import DEFAULT_CORES, DEFAULT_MEMORY_MIB, HARNESSES, STAGES, capabilities
from lab_access import ROLES, Problem
from worker import BoardError, NoRedirect, board_url, stopped, validate_url

# A prompted credential stays out of the shell environment and subprocesses.
_prompted_token = ContextVar("prompted_token", default=None)


def _request(url, path, data=None):
    headers = {"Content-Type": "application/json"}
    token = _prompted_token.get() or os.getenv("RESEARCH_OS_TOKEN")
    if token:
        if not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("Invalid board credential")
        headers["Authorization"] = "Bearer " + token
    req = Request(
        validate_url(url) + "/api/" + path,
        headers=headers,
        data=json.dumps(data, allow_nan=False).encode() if data is not None else None,
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(
            req, timeout=10
        ) as response:
            return json.load(response)
    except HTTPError as error:
        error.close()
        raise BoardError(error.code) from None


def post(url, action, data):
    return _request(url, "workers/" + action, data)


class NodeError(RuntimeError):
    """Locally authored, credential-free diagnostic."""


def local_check(args, doctor):
    if args.harness == "cpu":
        return "Built-in CPU harness"
    if args.harness == "custom":
        if (
            not args.executable
            or not args.executable.is_file()
            or not os.access(args.executable, os.X_OK)
        ):
            raise NodeError("Set --executable to a trusted executable file")
        return "Custom executable present (not launched)"
    binary = shutil.which(args.harness)
    if not binary:
        raise NodeError(f"Install {args.harness} or add it to PATH before registering")
    if not doctor:
        return
    with tempfile.TemporaryDirectory() as folder:
        try:
            result = subprocess.run(
                [str(Path(binary).absolute()), "--version"],
                cwd=folder,
                env={
                    k: os.environ[k]
                    for k in ("PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR")
                    if k in os.environ
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise NodeError(
                f"Check that {args.harness} --version runs successfully"
            ) from None
    version = re.search(
        rb"(?<![0-9.])([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})(?![0-9.])", result.stdout
    )
    if not version:
        raise NodeError(
            f"Could not identify the {args.harness} CLI version. Check your PATH"
        )
    return f"{args.harness} {version[1].decode('ascii')}"


def check_session(args):
    info = _request(args.url, "session")
    if (
        not isinstance(info, dict)
        or info.get("role") not in ROLES
        or not info.get("project")
    ):
        raise NodeError("Unexpected session response. Check the Research OS board URL")
    role = info["role"]
    if "scope" in info:
        scope = info["scope"]
        if getattr(args, "allow_literature", False):
            raise NodeError(
                "Agent keys cannot retrieve literature. Remove --allow-literature"
            )
        if (
            not isinstance(scope, dict)
            or scope.get("harness") != args.harness
            or scope.get("model") != args.model
            or not isinstance(scope.get("stages"), list)
            or not all(stage in scope["stages"] for stage in args.stages)
        ):
            raise NodeError(
                "Agent key mismatch. Check --harness, --model and --stages against the issued key"
            )
    print(f"Board session OK. Role: {role}.")
    if role != "worker" and info["project"] != "local":
        print("This credential has broader access. Prefer a dedicated worker key.")
    if args.harness != "cpu":
        print("Check provider sign-in, model access and quota separately.")
    print("No worker registered, job claimed or model called.")


def diagnostic(error):
    if isinstance(error, (NodeError, Problem)):
        return str(error)
    if isinstance(error, BoardError):
        reason = {
            400: "Check the registration fields and stage output format",
            401: "Use --prompt-token with an active Research OS worker key",
            403: "Check your board origin, worker permissions, model and assigned stages",
            409: "The assignment or registration changed. Check the board before restarting",
            429: "Rate limit reached. Wait before reconnecting",
        }.get(error.status, "Check the Research OS board URL and service status")
        return f"HTTP {error.status}. {reason}"
    if isinstance(error, subprocess.TimeoutExpired):
        return "Harness timed out. Check provider availability and stage time limits"
    if isinstance(error, OSError):
        return "Connection or executable failed. Check the board URL, TLS and local executable"
    if isinstance(error, (ValueError, TypeError, KeyError, RecursionError)):
        return "Invalid stage or response. Check worker configuration and required JSON fields"
    if str(error) == "Worker stop file present":
        return "Worker stop file present"
    return "Check the harness installation, provider sign-in, model access and remaining quota"


def execute(args, session, job):
    import reasoning

    ticket = {**session, "lease": job["lease"]}

    def heartbeat():
        stopped(args)
        if post(args.url, "heartbeat", ticket).get("active") is not True:
            raise NodeError("Job was cancelled or its lease expired")
        stopped(args)

    try:
        if (
            job["stage"] not in args.stages
            or job.get("model", args.model) != args.model
        ):
            raise NodeError(
                "Unexpected job stage or model. Check the registered model and stages"
            )
        timeout = min(args.timeout, job["timeout"])
        if not 0 < timeout <= args.timeout:
            raise ValueError("Invalid job timeout")
        # No board credentials or lease IDs are exposed to the reasoning adapter.
        brief = {
            key: job[key]
            for key in (
                "stage",
                "objective",
                "context",
                "steps",
                "index",
                "results",
                "max_steps",
            )
        }
        if job.get("parallel"):
            brief.update(parallel=True, dependencies=job["dependencies"])
        if job.get("literature_query"):
            if not getattr(args, "allow_literature", False):
                raise NodeError("Literature retrieval was not authorized for this node")
            brief["literature_query"] = job["literature_query"]
        heartbeat()
        output = reasoning.perform(
            brief,
            args.harness,
            args.model,
            timeout,
            executable=args.executable,
            heartbeat=heartbeat,
        )
        heartbeat()
        post(args.url, "submit", {**ticket, "output": output})
    except (Exception, KeyboardInterrupt):
        try:
            post(
                args.url,
                "fail",
                {**ticket, "message": "Worker stopped before successful submission"},
            )
        except (OSError, RuntimeError, ValueError):
            pass
        raise
    print(f"Submitted {job['stage']} for objective {job['objective_id']}", flush=True)


def serve(args):
    stopped(args)
    registration = {
        "parallel_capable": True,
        "name": args.name,
        "model": args.model,
        "harness": args.harness,
        "stages": args.stages,
        "literature": getattr(args, "allow_literature", False),
        "cpu_cores": getattr(args, "cpu_cores", DEFAULT_CORES),
        "memory_mib": getattr(args, "memory_mib", DEFAULT_MEMORY_MIB),
    }
    capabilities(registration)
    doctor = getattr(args, "doctor", False)
    local = local_check(args, doctor)
    if doctor:
        print(f"Local check OK. {local}.")
        check_session(args)
        return
    session = post(args.url, "register", registration)
    session = {key: session[key] for key in ("id", "secret")}
    print(f"Connected as worker {session['id']} ({', '.join(args.stages)})", flush=True)
    deadline = time.monotonic() + args.watch_seconds
    completed = 0
    while completed < args.limit and (
        not args.watch_seconds or time.monotonic() < deadline
    ):
        stopped(args)
        job = post(args.url, "poll", session)["job"]
        if job is not None:
            execute(args, session, job)
            completed += 1
        elif not args.watch_seconds:
            break
        else:
            until = min(time.monotonic() + args.poll_interval, deadline)
            while (remaining := until - time.monotonic()) > 0:
                stopped(args)
                time.sleep(min(1, remaining))
    return completed


def _daily_limit(value):
    if value == "none":
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value) or int(value) > 10000:
        raise argparse.ArgumentTypeError("Use 1..10000 or none")
    return int(value)


def _policy_response(data):
    if (
        not isinstance(data, dict)
        or type(data.get("paused")) is not bool
        or "daily_limit" not in data
        or (
            data["daily_limit"] is not None
            and (
                type(data["daily_limit"]) is not int
                or not 1 <= data["daily_limit"] <= 10000
            )
        )
        or type(data.get("used")) is not int
        or data["used"] < 0
        or not isinstance(data.get("day"), str)
        or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", data["day"])
    ):
        raise NodeError("Unexpected contribution policy response. Check the board URL")
    return data


def contribution(args):
    policy = _policy_response(_request(args.url, "workers/policy"))
    if not args.contribution_status:
        update = {
            "expected": {k: policy[k] for k in ("paused", "daily_limit")},
            "paused": policy["paused"] if args.paused is None else args.paused,
            "daily_limit": getattr(args, "daily_limit", policy["daily_limit"]),
        }
        policy = _policy_response(post(args.url, "policy", update))
    limit = policy["daily_limit"]
    status = "paused" if policy["paused"] else "enabled"
    if not policy["paused"] and limit is not None and policy["used"] >= limit:
        status = "daily limit reached"
    print(
        f"Objective contributions {status} for this credential. "
        f"{policy['day']} UTC: {policy['used']} stage starts, "
        f"daily limit {limit if limit is not None else 'none'}."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--url", default=board_url())
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Check the local harness and board session without claiming work",
    )
    parser.add_argument(
        "--prompt-token",
        action="store_true",
        help="Read the Research OS key securely from a terminal",
    )
    parser.add_argument(
        "--session", type=int, help="Serve one private research session"
    )
    controls = parser.add_argument_group(
        "objective contributions (control only, then exit)"
    )
    state = controls.add_mutually_exclusive_group()
    state.add_argument(
        "--contribution-status",
        action="store_true",
        help="Show this credential's stage starts and policy",
    )
    state.add_argument(
        "--pause",
        dest="paused",
        action="store_const",
        const=True,
        help="Pause new objective stages across this credential's nodes",
    )
    state.add_argument(
        "--resume",
        dest="paused",
        action="store_const",
        const=False,
        help="Allow new stages within existing limits",
    )
    controls.add_argument(
        "--daily-limit",
        type=_daily_limit,
        default=argparse.SUPPRESS,
        metavar="N|none",
        help="Set or remove this credential's UTC daily stage-start limit",
    )
    parser.add_argument("--name")
    parser.add_argument("--stages", default=",".join(STAGES))
    parser.add_argument("--harness", choices=HARNESSES, default="cpu")
    parser.add_argument("--model")
    parser.add_argument(
        "--cpu-cores",
        type=int,
        default=DEFAULT_CORES,
        help="Declare 1–256 CPU cores available for a job (default 1)",
    )
    parser.add_argument(
        "--memory-mib",
        type=int,
        default=DEFAULT_MEMORY_MIB,
        help="Declare 64–1048576 MiB available for a job (default 256)",
    )
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--watch-seconds", type=int, default=0)
    parser.add_argument("--poll-interval", type=int, default=2)
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--allow-external", action="store_true")
    parser.add_argument(
        "--allow-literature",
        action="store_true",
        help="Permit public literature queries on this node",
    )
    parser.add_argument(
        "--companion", choices=["install", "status", "uninstall", "run"]
    )
    parser.add_argument(
        "--allow-experiments",
        action="store_true",
        help="Run explicitly queued session experiments in Docker",
    )
    parser.add_argument(
        "--allow-autonomy",
        action="store_true",
        help="Run owner-approved research loops with model calls and sandbox experiments",
    )
    args = parser.parse_args()
    control = (
        args.contribution_status or args.paused is not None or hasattr(args, "daily_limit")
    )
    if args.contribution_status and hasattr(args, "daily_limit"):
        parser.error("--contribution-status is read-only")
    if control and (args.doctor or args.session is not None or args.companion):
        parser.error("Use contribution controls separately from doctor or session commands")
    if args.allow_autonomy and not args.allow_experiments:
        parser.error("--allow-autonomy requires --allow-experiments")
    if (args.allow_experiments or args.companion) and (
        not args.session or args.session < 1
    ):
        parser.error("Select a session for the desktop companion or experiments")
    if args.name is None:
        args.name = "CPU node" if args.harness == "cpu" else f"{args.harness} node"
    args.stages = [s.strip() for s in args.stages.split(",")]
    if args.harness == "cpu":
        args.model = args.model or "cpu"
    elif not control and not args.model:
        parser.error("External harnesses require an exact --model identifier")
    elif not (control or args.doctor or args.allow_external):
        parser.error(
            "External harnesses require --allow-external and a concrete --model"
        )
    if not 1 <= args.limit <= 100 or not 1 <= args.timeout <= 300:
        parser.error("Use --limit 1..100 and --timeout 1..300")
    if not 0 <= args.watch_seconds <= 3600 or not 1 <= args.poll_interval <= 10:
        parser.error("Use --watch-seconds 0..3600 and --poll-interval 1..10")
    marker = None
    try:
        try:
            args.url = validate_url(args.url)
        except ValueError:
            raise NodeError(
                "Use an HTTPS board origin or HTTP on loopback without credentials or a path"
            ) from None
        if args.prompt_token:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    token = getpass.getpass(
                        f"Research OS worker key for {args.url}: "
                    ).strip()
            except (EOFError, OSError, getpass.GetPassWarning):
                raise NodeError(
                    "Use an interactive terminal or set RESEARCH_OS_TOKEN securely"
                ) from None
            if (
                not token
                or not token.isascii()
                or not token.isprintable()
                or " " in token
            ):
                raise NodeError("Enter a valid Research OS worker key")
            marker = _prompted_token.set(token)
        if control:
            return contribution(args)
        if args.companion:
            import companion

            return companion.main(
                args, _prompted_token.get() or os.getenv("RESEARCH_OS_TOKEN")
            )
        if args.session is not None:
            import session_runner

            if args.session < 1 or args.harness == "cpu" or args.allow_literature:
                raise NodeError(
                    "Choose a research session and a text harness without literature search"
                )
            version = local_check(args, args.doctor)
            count = session_runner.serve(args, _request, version)
        else:
            count = serve(args)
        if not args.doctor:
            print(f"Completed {count} stage(s).")
    except (
        Problem,
        RuntimeError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"Node stopped: {diagnostic(error)}\n")
    finally:
        if marker is not None:
            _prompted_token.reset(marker)


if __name__ == "__main__":
    main()
