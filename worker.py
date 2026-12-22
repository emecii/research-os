"""Research OS local CPU worker. Requires Python 3.10+."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import selectors
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class BoardError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Board request failed (HTTP {status})")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def board_url():
    return os.getenv("RESEARCH_OS_URL") or f"http://127.0.0.1:{int(os.getenv('RESEARCH_OS_PORT', '8765'))}"


def validate_url(url):
    parts = urlsplit(url)
    if (not parts.hostname or parts.username is not None or parts.query or parts.fragment
            or parts.path not in ("", "/") or parts.port == 0 or "\\" in url
            or any(ord(c) <= 32 or ord(c) >= 127 for c in url)):
        raise ValueError("Board URL must be an origin without credentials, path or query")
    if parts.scheme != "https" and not (
            parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")):
        raise ValueError("Use HTTPS for remote boards or HTTP on loopback")
    return url.rstrip("/")


def parse_spec(text):
    """Strict research.md v1 subset. Reject unknown metadata rather than losing constraints."""
    match = re.fullmatch(
        r"---\nmodel: ([\w./-]+)\n---\n+# ([^\n]+)\n(.+?)\n## Success criteria\n(.+)",
        text.strip(), flags=re.S)
    if not match:
        raise ValueError("Expected model front matter, # Title, body and ## Success criteria")
    model, title, body, bullets = match.groups()
    lines = [line.strip() for line in bullets.splitlines() if line.strip()]
    if not lines or any(not line.startswith("- ") for line in lines):
        raise ValueError("Expected one '- ' bullet per criterion")
    return dict(title=title.strip(), description=body.strip(), model=model,
                criteria=[line[2:].removeprefix("[ ] ").strip() for line in lines])


def api(url, path="", **body):
    return board_request(url, "/api/tasks" + path, body or None)


def board_request(url, path, body=None):
    origin = validate_url(url)
    headers = {"Content-Type": "application/json"}
    if token := os.environ.get("RESEARCH_OS_TOKEN"):
        if not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("Malformed board token")
        headers["Authorization"] = "Bearer " + token
    request = Request(origin + path,
                      data=json.dumps(body).encode() if body is not None else None, headers=headers)
    # Do not forward credentials to redirects or environment-configured HTTP proxies.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as error:
        error.close()
        raise BoardError(error.code) from None


def feedback(task):
    return next((event["message"] for event in reversed(task.get("events", []))
                 if event.get("kind") == "reopen" or
                 ("kind" not in event and event["message"].startswith("Task reopened"))), "")


def demo(task):
    data = re.findall(r"^Data: (.+)$", task["description"], flags=re.M)
    if len(data) != 1:
        raise ValueError("Expected one Data: [numbers] line")
    values = json.loads(data[0])
    if (type(values) is not list or len(values) < 2 or
            any(type(x) not in (int, float) or not math.isfinite(x) for x in values)):
        raise ValueError("Expected at least two finite numeric values")
    sensitivity = ""
    if feedback(task):
        reduced = sorted(values)[:-1]
        sensitivity = (f"\nSensitivity check after review: omitting one maximum leaves "
                       f"n = {len(reduced)}, mean {statistics.mean(reduced):.3f}. "
                       "This fixed check may not address all reviewer requests.")
    return {
        "findings": (
            f"CPU summary (input units) · n = {len(values)}\n"
            f"Mean {statistics.mean(values):.3f} · median {statistics.median(values):.3f}\n"
            f"Sample standard deviation {statistics.stdev(values):.3f} (n − 1)\n"
            f"Minimum {min(values):.3f} · maximum {max(values):.3f}\n"
            "These observations alone cannot establish causality or performance on other inputs." + sensitivity
        ),
        "artifacts": [],
    }


MAX_HARNESS_OUTPUT = 1024 * 1024
HEARTBEAT_SECONDS = 5


def provider_command(harness, model, schema=None):
    """Use operator-selected providers only. Never obtain flags from a brief."""
    if not isinstance(model, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model
    ):
        raise ValueError("Select a concrete model for the external harness")
    if harness == "codex":
        cmd = [
            "codex",
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--ignore-user-config",
            "--ignore-rules",
            "--model",
            model,
            "-c",
            'web_search="disabled"',
        ]
        for feature in (
            "shell_tool",
            "unified_exec",
            "apps",
            "plugins",
            "hooks",
            "multi_agent",
            "computer_use",
            "browser_use",
            "image_generation",
            "view_image",
            "code_mode_host",
        ):
            cmd.extend(["--disable", feature])
        if schema is not None:
            cmd.extend(["--output-schema", "stage.schema.json"])
        return [*cmd, "-"]
    if harness == "claude":
        cmd = [
            "claude",
            "-p",
            "--safe-mode",
            "--tools",
            "",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--permission-mode",
            "dontAsk",
            "--model",
            model,
        ]
        if schema is not None:
            cmd.extend(["--output-format", "json", "--json-schema", json.dumps(schema)])
        return cmd
    raise ValueError("Unknown research harness")


def _exchange(proc, payload, timeout, heartbeat, on_chunk=None):
    """Pump both pipes, including large briefs, without unbounded communicate() buffers."""
    deadline = time.monotonic() + timeout
    pulse = time.monotonic() + HEARTBEAT_SECONDS
    data = memoryview(payload.encode("utf-8"))
    output = bytearray()
    with selectors.DefaultSelector() as streams:
        streams.register(proc.stdout, selectors.EVENT_READ)
        if data:
            os.set_blocking(proc.stdin.fileno(), False)
            streams.register(proc.stdin, selectors.EVENT_WRITE)
        else:
            proc.stdin.close()
        while streams.get_map() or proc.poll() is None:
            now = time.monotonic()
            if now >= deadline:
                raise subprocess.TimeoutExpired(proc.args, timeout)
            if heartbeat and now >= pulse:
                heartbeat()
                pulse = time.monotonic() + HEARTBEAT_SECONDS
                continue
            interval = (min(deadline, pulse) if heartbeat else deadline) - now
            if not streams.get_map():
                try:
                    proc.wait(timeout=interval)
                except subprocess.TimeoutExpired:
                    pass
                continue
            for key, _ in streams.select(interval):
                if key.fileobj is proc.stdin:
                    try:
                        data = data[os.write(key.fd, data[:16384]) :]
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        data = data[:0]
                    if not data:
                        streams.unregister(proc.stdin)
                        proc.stdin.close()
                else:
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        streams.unregister(proc.stdout)
                    output.extend(chunk)
                    if len(output) > MAX_HARNESS_OUTPUT:
                        raise ValueError("Harness output exceeds 1 MiB")
                    if chunk and on_chunk:
                        on_chunk(chunk)
    if proc.returncode:
        raise RuntimeError(f"Harness exited with status {proc.returncode}")
    return output.decode("utf-8").strip()


def invoke(command, payload, timeout, heartbeat=None, *, output_schema=None, on_chunk=None):
    with tempfile.TemporaryDirectory() as workdir:
        if output_schema is not None:
            (Path(workdir) / "stage.schema.json").write_text(
                json.dumps(output_schema), encoding="utf-8"
            )
        env = {k: v for k, v in os.environ.items() if not k.startswith("RESEARCH_OS_")}
        # Native CLI diagnostics may echo a whole prompt. Keep them out of worker logs.
        with subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=workdir,
            start_new_session=True,
            env=env,
        ) as proc:
            try:
                return _exchange(proc, payload, timeout, heartbeat, on_chunk)
            except BaseException:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise


def execute(task, args, heartbeat=None):
    if args.harness == "demo":
        return demo(task)
    brief = {k: task[k] for k in ("id", "model", "title", "description", "criteria")}
    brief["review"] = feedback(task)
    brief["run_model"] = args.model
    payload = json.dumps(brief)
    extra = (heartbeat,) if heartbeat else ()
    if args.harness == "custom":
        result = json.loads(invoke([str(args.executable.resolve())], payload, args.timeout, *extra))
        if not isinstance(result, dict) or not isinstance(result.get("findings"), str):
            raise ValueError("Custom harness must return a JSON object with findings")
        return {"findings": result["findings"], "artifacts": result.get("artifacts", [])}
    command = provider_command(args.harness, args.model)
    prompt = ("Analyze only the supplied research data. Do not use tools or access files. "
              "Return concise findings, evidence and limitations. State any unmet criteria.\n")
    return {"findings": invoke(command, prompt + payload, args.timeout, *extra), "artifacts": []}


def stopped(args):
    stop = getattr(args, "stop_file", None)
    if stop and stop.exists():
        raise RuntimeError("Worker stop file present")


def drain(args, deadline=None):
    stopped(args)
    tasks = api(args.url)
    count = 0
    for row in reversed(tasks):
        stopped(args)
        if deadline is not None and time.monotonic() >= deadline:
            break
        if row["status"] != "open" or (args.id is not None and row["id"] != args.id):
            continue
        if row["model"] != args.model and not (row["model"] == "any" and args.harness not in ("demo", "campaign")):
            continue
        path = f'/{row["id"]}/'
        try:
            claimed = api(args.url, path + "claim", worker=args.worker, model=args.model)
        except BoardError as exc:
            if exc.status == 409:
                continue  # Another worker won the race.
            raise
        lease = claimed.pop("lease")
        try:
            api(args.url, path + "progress", lease=lease, message=f"Running {args.harness} on CPU")
            stopped(args)
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("Dispatch window closed while claiming")

            def progress(message="Worker heartbeat"):
                stopped(args)
                api(args.url, path + "progress", lease=lease, message=message)
                stopped(args)
            if args.harness == "campaign":
                import campaign
                result = campaign.run(claimed, progress, args.timeout, args.checkpoint_dir, args.url)
            else:
                result = execute(claimed, args, progress)
            stopped(args)
            api(args.url, path + "submit", lease=lease, **result)
        except (Exception, KeyboardInterrupt):
            try:
                api(args.url, path + "release", lease=lease, message="Worker stopped before submission")
            except (OSError, RuntimeError):
                pass  # Cancelled, revoked or unreachable. Preserve the original failure.
            raise
        print(f'Submitted #{row["id"]} for review')
        count += 1
        if count >= args.limit:
            break
    if not count and deadline is None:
        print("No compatible open tasks.")
    return count


def watch(args):
    """A bounded dispatch window. The limit covers all queue snapshots together."""
    deadline = time.monotonic() + args.watch_seconds
    while args.limit and time.monotonic() < deadline:
        args.limit -= drain(args, deadline)
        next_poll = min(deadline, time.monotonic() + args.poll_interval)
        while args.limit:
            stopped(args)
            remaining = next_poll - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(1, remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=board_url())
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("post").add_argument("file", type=Path)
    run = commands.add_parser("run")
    run.add_argument("--watch-seconds", type=int, default=0)
    run.add_argument("--poll-interval", type=int, default=10)
    run.add_argument("--stop-file", type=Path)
    run.add_argument("--checkpoint-dir", type=Path, default=Path(".runs"))
    run.add_argument("--worker", default="local-cpu")
    run.add_argument("--harness", required=True, choices=["demo", "campaign", "codex", "claude", "custom"])
    run.add_argument("--model")
    run.add_argument("--id", type=int)
    run.add_argument("--limit", type=int, default=1)
    run.add_argument("--timeout", type=int, default=120)
    run.add_argument("--executable", type=Path)
    run.add_argument("--allow-external", action="store_true")
    args = parser.parse_args()
    if args.command == "post":
        task = api(args.url, **parse_spec(args.file.read_text(encoding="utf-8")))
        print(f'Posted #{task["id"]}: {task["title"]}')
    elif args.command == "list":
        for task in api(args.url):
            print(f'#{task["id"]} [{task["status"]}] ({task["model"]}) {task["title"]}')
    else:
        if not 1 <= args.limit <= 20 or not 1 <= args.timeout <= 300:
            parser.error("Use --limit 1..20 and --timeout 1..300 seconds")
        if args.harness in ("demo", "campaign"):
            args.model = args.harness
        elif not args.allow_external or not args.model or args.model in ("any", "demo", "campaign"):
            parser.error("External execution requires --allow-external and a concrete --model")
        if args.harness == "custom" and not args.executable:
            parser.error("Custom execution requires --executable")
        if not 0 <= args.watch_seconds <= 3600 or not 2 <= args.poll_interval <= 300:
            parser.error("Use --watch-seconds 0..3600 and --poll-interval 2..300 seconds")
        if args.watch_seconds:
            watch(args)
        else:
            drain(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, ArithmeticError, subprocess.SubprocessError) as exc:
        sys.exit(f"Worker stopped: {exc}")
