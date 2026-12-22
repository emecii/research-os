"""Serve a bounded number of Research OS objective stages on this computer."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from fleet import DEFAULT_CORES, DEFAULT_MEMORY_MIB, HARNESSES, STAGES, capabilities
from lab_access import Problem
from worker import BoardError, NoRedirect, board_url, stopped, validate_url


def post(url, action, data):
    headers = {"Content-Type": "application/json"}
    token = os.getenv("RESEARCH_OS_TOKEN")
    if token:
        if not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("Invalid board credential")
        headers["Authorization"] = "Bearer " + token
    req = Request(
        validate_url(url) + "/api/workers/" + action,
        headers=headers,
        data=json.dumps(data, allow_nan=False).encode(),
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(
            req, timeout=10
        ) as response:
            return json.load(response)
    except HTTPError as error:
        error.close()
        raise BoardError(error.code) from None


def execute(args, session, job):
    import reasoning

    ticket = {**session, "lease": job["lease"]}

    def heartbeat():
        stopped(args)
        if post(args.url, "heartbeat", ticket).get("active") is not True:
            raise RuntimeError("Job was cancelled or its lease expired")
        stopped(args)

    try:
        if (
            job["stage"] not in args.stages
            or job.get("model", args.model) != args.model
        ):
            raise RuntimeError("Unexpected job stage or model")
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
        if job.get("literature_query"):
            if not getattr(args, "allow_literature", False):
                raise RuntimeError(
                    "Literature retrieval was not authorized for this node"
                )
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
        "name": args.name,
        "model": args.model,
        "harness": args.harness,
        "stages": args.stages,
        "literature": getattr(args, "allow_literature", False),
        "cpu_cores": getattr(args, "cpu_cores", DEFAULT_CORES),
        "memory_mib": getattr(args, "memory_mib", DEFAULT_MEMORY_MIB),
    }
    session = post(args.url, "register", capabilities(registration))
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=board_url())
    parser.add_argument("--name", default="CPU node")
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
    args = parser.parse_args()
    args.stages = [s.strip() for s in args.stages.split(",")]
    if args.harness == "cpu":
        args.model = args.model or "cpu"
    elif not args.allow_external or not args.model:
        parser.error(
            "External harnesses require --allow-external and a concrete --model"
        )
    if args.harness == "custom" and (
        not args.executable
        or not args.executable.is_file()
        or not os.access(args.executable, os.X_OK)
    ):
        parser.error("Specify a trusted executable with --executable")
    if not 1 <= args.limit <= 100 or not 1 <= args.timeout <= 300:
        parser.error("Use --limit 1..100 and --timeout 1..300")
    if not 0 <= args.watch_seconds <= 3600 or not 1 <= args.poll_interval <= 10:
        parser.error("Use --watch-seconds 0..3600 and --poll-interval 1..10")
    try:
        print(f"Completed {serve(args)} stage(s).")
    except (
        Problem,
        RuntimeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"Node stopped: {error}\n")


if __name__ == "__main__":
    main()
