"""Run a private session through the local CLI, with no board secrets in prompts."""

import json
import re
import time

import worker


class Stream:
    """Project only public assistant messages. Never transmit tool or reasoning events."""

    def __init__(self, harness, send):
        self.harness = harness
        self.send = send
        self.buffer = b""
        self.parts = {}
        self.result = None
        self.last = 0
        self.failed = False

    def event(self, event):
        kind = event.get("type")
        if self.harness == "codex":
            if kind in ("item.completed", "item.updated"):
                item = event["item"]
                if item.get("type") == "agent_message":
                    self.parts[item["id"]] = item["text"]
            if kind == "turn.failed":
                self.failed = True
        elif kind == "stream_event":
            data = event["event"]
            delta = data.get("delta", {})
            if (
                data.get("type") == "content_block_delta"
                and delta.get("type") == "text_delta"
            ):
                key = data.get("index", 0)
                self.parts[key] = self.parts.get(key, "") + delta["text"]
        elif kind == "result":
            self.failed = (
                bool(event.get("is_error")) or event.get("subtype") != "success"
            )
            self.result = event.get("result")

    def feed(self, chunk):
        self.buffer += chunk
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line.strip():
                self.event(json.loads(line))
        if self.parts and time.monotonic() - self.last >= 1:
            self.send(self.text()[:64000])
            self.last = time.monotonic()

    def text(self):
        return self.result or "\n\n".join(self.parts.values())

    def finish(self):
        self.feed(b"\n")
        if self.failed or (self.harness == "claude" and not self.result):
            raise RuntimeError("Provider failed")
        return self.text()


def unpack(text):
    text = text.strip()
    done = text.splitlines()[-1:] == ["[DONE]"]
    if done:
        text = text[:-6].rstrip()
    files = []

    def extract(m):
        name, content = m.groups()
        files.append(dict(name=name, content=content))
        return "Updated file: " + name

    body = re.sub(
        r"^\x60{3}file:([^\r\n]+)\r?\n(.*?)^\x60{3}[ \t]*\r?$",
        extract,
        text,
        flags=re.M | re.S,
    )
    if not body.strip() or len(body) > 64000:
        raise ValueError("Invalid assistant message")
    return dict(text=body, files=files, done=done)


def _autonomy_enabled(args):
    return getattr(args, "allow_experiments", False) and getattr(
        args, "allow_autonomy", False
    )


def _check_job(args, job, maximum):
    """Apply local consent and runtime limits before invoking either executable."""
    autonomous = job.get("autonomous", False)
    if type(autonomous) is not bool or (autonomous and not _autonomy_enabled(args)):
        raise ValueError("Autonomous execution requires local approval")
    timeout = job.get("timeout")
    if type(timeout) is not int or not 1 <= timeout <= maximum:
        raise ValueError("Invalid assignment timeout")
    return autonomous, timeout


def run_turn(args, job, post):
    lease = job["lease"]
    partial = ""

    def pulse(text=None):
        nonlocal partial
        worker.stopped(args)
        if text is not None:
            partial = text
        if not post("pulse", dict(lease=lease, partial=partial)).get("active"):
            raise RuntimeError("Session interrupted")

    try:
        if job["model"] != args.model or job["harness"] != args.harness:
            raise ValueError("Mismatched assignment")
        autonomous, timeout = _check_job(args, job, 180)
        pulse()
        timeout = min(args.timeout, timeout)
        if args.harness == "custom":
            text = worker.invoke(
                [str(args.executable.resolve())],
                job["prompt"],
                timeout,
                heartbeat=pulse,
            )
        else:
            command = worker.provider_command(args.harness, args.model)
            if args.harness == "codex":
                command.insert(-1, "--json")
            else:
                command.extend(
                    [
                        "--verbose",
                        "--output-format",
                        "stream-json",
                        "--include-partial-messages",
                    ]
                )
            # Structured proposals are private until the board validates the
            # complete response. Keep cancellation heartbeats free of draft JSON.
            stream = Stream(args.harness, (lambda _: None) if autonomous else pulse)
            worker.invoke(
                command, job["prompt"], timeout, heartbeat=pulse, on_chunk=stream.feed
            )
            text = stream.finish()
            if autonomous and args.harness == "codex" and stream.parts:
                # A Codex progress message may precede its final JSON response.
                text = next(reversed(stream.parts.values()))
        if autonomous:
            if not isinstance(text, str) or not text.strip() or len(text) > 64000:
                raise ValueError("Invalid autonomous response")
            result = dict(text=text, files=[], done=True)
        else:
            result = unpack(text)
        pulse()
        post("finish", dict(lease=lease, **result))
    except (Exception, KeyboardInterrupt):
        try:
            post(
                "fail",
                dict(
                    lease=lease,
                    message="Turn interrupted. Check the local harness, model access, output limits and connection before retrying.",
                ),
            )
        except Exception:
            pass
        raise


def experiment_turn(args, job, post):
    import sandbox_run

    def pulse():
        worker.stopped(args)
        if not post("experiment-pulse", dict(lease=job["lease"])).get("active"):
            raise RuntimeError("Experiment interrupted")

    try:
        _, timeout = _check_job(args, job, 20)
        if not args.allow_experiments or job["image_digest"] != sandbox_run.IMAGE:
            raise ValueError("Image mismatch")
        pulse()
        result = sandbox_run.run_experiment(
            [{"name": "experiment.py", "content": job["script"]}, *job["inputs"]],
            timeout=timeout,
            heartbeat=pulse,
        )
    except Exception:
        post(
            "experiment-finish",
            dict(
                lease=job["lease"],
                error="Sandbox unavailable or limit exceeded. Check Docker, the pinned image and output sizes.",
            ),
        )
        return
    post("experiment-finish", dict(lease=job["lease"], result=result))


def serve(args, request, version):
    info = request(args.url, "session")
    scope = info.get("scope", {})
    if info["project"] != "local" and (
        scope.get("session_id") != args.session
        or scope.get("model") != args.model
        or scope.get("harness") != args.harness
    ):
        raise ValueError("Session key mismatch")
    if args.doctor:
        print(f"{version} · Session {args.session} verified. No model call made.")
        return

    def post(action, body):
        return request(args.url, f"sessions/{args.session}/{action}", body)

    capabilities = {"autonomy": True} if _autonomy_enabled(args) else {}
    completed = 0
    end = time.monotonic() + args.watch_seconds
    print(
        f"Serving session {args.session} with {args.harness} · {args.model}", flush=True
    )
    while completed < args.limit and (not args.watch_seconds or time.monotonic() < end):
        worker.stopped(args)
        if getattr(args, "allow_experiments", False):
            experiment = post("experiment-poll", capabilities)["job"]
            if experiment:
                experiment_turn(args, experiment, post)
                completed += 1
                print(f"Submitted experiment {experiment['id']}", flush=True)
                continue
        job = post("poll", capabilities)["job"]
        if job:
            run_turn(args, job, post)
            completed += 1
            print(f"Submitted turn {completed}", flush=True)
        elif args.watch_seconds:
            time.sleep(args.poll_interval)
        else:
            break
    return completed
