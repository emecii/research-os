"""Private child of Research OS for Mac. One scoped session per process.

Launch with python3 -I -B -u desktop_runner.py. The parent sends one bounded JSON
line on stdin. Only state events go back over stdout. Never persist the key.
"""

import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
from contextlib import redirect_stdout
from http.client import HTTPException
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import node
import session_runner
import worker

PILOT = "https://107.170.16.15"
MAX_REQUEST = 4096


def settings(raw):
    if len(raw) > MAX_REQUEST:
        raise ValueError
    data = json.loads(raw)
    required = {"url", "session", "model", "harness", "token"}
    if (
        not isinstance(data, dict)
        or not required <= data.keys()
        or (data.keys() - required - {"experiments", "autonomy"})
    ):
        raise ValueError
    url = worker.validate_url(data["url"])
    if url != PILOT and not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", url):
        raise ValueError
    if type(data["session"]) is not int or not 0 < data["session"] < 10**18:
        raise ValueError
    if not re.fullmatch(r"ros_agent_[A-Za-z0-9_-]{43}", data["token"]):
        raise ValueError
    # Reuse the CLI allowlist and model validation without invoking a provider.
    worker.provider_command(data["harness"], data["model"])
    experiments = data.get("experiments", False)
    autonomy = data.get("autonomy", False)
    if (
        type(experiments) is not bool
        or type(autonomy) is not bool
        or (autonomy and not experiments)
    ):
        raise ValueError
    return SimpleNamespace(
        url=url,
        session=data["session"],
        harness=data["harness"],
        model=data["model"],
        allow_experiments=experiments,
        allow_autonomy=autonomy,
        doctor=False,
        timeout=180,
        watch_seconds=3600,
        poll_interval=2,
        limit=20,
    ), data["token"]


def monitor(args, emit):
    """Repeat bounded watches. A reconnect never replays a claimed turn."""
    failures = 0
    state = None
    experiment = None

    def request(url, path, data=None):
        nonlocal failures, state, experiment
        response = node._request(url, path, data)
        if path.endswith("/experiment-poll") and response.get("job"):
            experiment = response["job"]["lease"]
        elif path.endswith("/experiment-finish"):
            experiment = None
        if path == "session":
            scope = response.get("scope") or {}
            if (
                response.get("role") != "worker"
                or not isinstance(scope, dict)
                or (scope.get("session_id"), scope.get("harness"), scope.get("model"))
                != (args.session, args.harness, args.model)
            ):
                raise worker.BoardError(403)
        elif path.endswith(("/poll", "/experiment-poll")):
            if state != "connected":
                emit("connected")
                state = "connected"
            failures = 0
        return response

    while True:
        try:
            with redirect_stdout(None):
                session_runner.serve(args, request, None)
            continue
        except KeyboardInterrupt:
            # The Docker runner kills the container on interruption. Release
            # its board lease too so it cannot appear active until expiration.
            if experiment:
                try:
                    node._request(
                        args.url,
                        f"sessions/{args.session}/experiment-finish",
                        {"lease": experiment, "error": "Desktop session closed."},
                    )
                except (OSError, HTTPException, RuntimeError, ValueError):
                    pass
            raise
        except worker.BoardError as exc:
            if exc.status in (401, 403, 404):
                emit(
                    "denied",
                    "Session access expired, was revoked, or does not match this agent. Reconnect the session.",
                )
                return 1
        except (
            OSError,
            HTTPException,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
        ):
            pass
        if state != "reconnecting":
            emit(
                "reconnecting",
                "Retrying the connection. Check the board and local provider sign-in.",
            )
            state = "reconnecting"
        failures = min(failures + 1, 7)
        time.sleep(random.uniform(0.8, 1.0) * min(2**failures, 120))


def _watch_parent(parent):
    while os.getppid() == parent:
        time.sleep(1)
    os.kill(os.getpid(), signal.SIGTERM)


def _terminate(*_):
    # session_runner and worker.invoke both handle this to clean up the lease
    # and any in-flight provider process group or Docker container.
    raise KeyboardInterrupt


def main():
    parent = os.getppid()
    signal.signal(signal.SIGTERM, _terminate)
    out = sys.stdout

    def emit(state, message=None):
        payload = {"state": state}
        if message:
            payload["message"] = message
        print(json.dumps(payload), file=out, flush=True)

    try:
        if parent <= 1:
            return 1
        threading.Thread(target=_watch_parent, args=(parent,), daemon=True).start()
        try:
            args, token = settings(sys.stdin.buffer.readline(MAX_REQUEST + 1))
        except (ValueError, TypeError, AttributeError, RecursionError):
            emit("error", "Invalid desktop session request.")
            return 1
        try:
            node.local_check(args, False)
        except node.NodeError:
            emit("error", "Install the selected agent and reopen Research OS.")
            return 1
        marker = node._prompted_token.set(token)
        try:
            emit("starting")
            return monitor(args, emit)
        finally:
            node._prompted_token.reset(marker)
    except KeyboardInterrupt:
        emit("stopped")
        return 0
    except Exception:  # noqa: BLE001 - never print untrusted errors to the bridge
        emit("error", "The session runner stopped. Reconnect to try again.")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (BrokenPipeError, KeyboardInterrupt):
        sys.exit(0)
