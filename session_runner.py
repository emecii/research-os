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
        pulse()
        timeout = min(args.timeout, job["timeout"])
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
            stream = Stream(args.harness, pulse)
            worker.invoke(
                command, job["prompt"], timeout, heartbeat=pulse, on_chunk=stream.feed
            )
            text = stream.finish()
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


def experiment_turn(job, post):
    import sandbox_run

    try:
        if job["image_digest"] != sandbox_run.IMAGE:
            raise ValueError("Image mismatch")
        result = sandbox_run.run_experiment(
            [{"name": "experiment.py", "content": job["script"]}, *job["inputs"]],
            timeout=20,
            heartbeat=lambda: post("experiment-pulse", dict(lease=job["lease"])),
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

    completed = 0
    end = time.monotonic() + args.watch_seconds
    print(
        f"Serving session {args.session} with {args.harness} · {args.model}", flush=True
    )
    while completed < args.limit and (not args.watch_seconds or time.monotonic() < end):
        worker.stopped(args)
        if getattr(args, "allow_experiments", False):
            experiment = post("experiment-poll", {})["job"]
            if experiment:
                experiment_turn(experiment, post)
                completed += 1
                print(f"Submitted experiment {experiment['id']}", flush=True)
                continue
        job = post("poll", {})["job"]
        if job:
            run_turn(args, job, post)
            completed += 1
            print(f"Submitted turn {completed}", flush=True)
        elif args.watch_seconds:
            time.sleep(args.poll_interval)
        else:
            break
    return completed
