"""Single local Studio turn, backed by a durable provider session.

Read one request from stdin, write a small response to stdout. Never put
questions, transcripts or provider output in process arguments or diagnostics.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import tomllib
import uuid
from contextlib import contextmanager


# The optional progress pipe carries fixed stage codes only. No message bodies,
# thought content, provider diagnostics or partial answers cross this boundary.
_last_event = ("", 0.0)


def activity(stage):
    global _last_event
    if os.environ.get("STUDIO_PROGRESS") != "1":
        return
    now = time.monotonic()
    if stage != _last_event[0] or now - _last_event[1] >= 1:
        print(stage, file=sys.stderr, flush=True)
        _last_event = stage, now


class TurnError(Exception):
    """A user-facing message containing no provider response data."""


class ActiveWriter(TurnError):
    """Do not take over a thread being written by another application."""


def session_id(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value):
        raise TurnError("Invalid provider session ID.")
    return str(uuid.UUID(value))


@contextmanager
def child(command, cwd):
    # A stopped turn must also stop CLI helpers. Keep stderr and transient
    # app-server records out of the notebook, including on failure.
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, cwd=cwd, start_new_session=True) as process:
        try:
            activity("started")
            yield process
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=0.75)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=1)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def codex_command(binary, cwd, allow_reads):
    args = [binary, "app-server", "--stdio", "-c", 'web_search="disabled"',
            "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"']
    flags = ["hooks", "plugins", "multi_agent", "apps", "browser_use", "computer_use",
             "shell_snapshot", "multi_agent_v2", "code_mode"]
    if not allow_reads:
        flags.extend(["shell_tool", "unified_exec"])
    for name in flags:
        args.extend(["--disable", name])
    # Empty tables merge with user configuration. Disable each external
    # server by name and verify the effective configuration before a turn.
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    configs = [home / "config.toml", *(d / ".codex/config.toml" for d in [cwd, *cwd.parents])]
    servers = set()
    for path in configs:
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 2_000_000:
            with path.open("rb") as stream:
                servers.update(tomllib.load(stream).get("mcp_servers", {}))
    for name in sorted(servers):
        if re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
    return args


class Codex:
    def __init__(self, process):
        self.process = process
        self.seq = 0

    def send(self, data):
        self.process.stdin.write(json.dumps(data, ensure_ascii=False).encode() + b"\n")
        self.process.stdin.flush()

    def receive(self):
        while True:
            raw = self.process.stdout.readline(8_000_000)
            if not raw or not raw.endswith(b"\n"):
                raise TurnError("Codex stopped. Check the installed CLI and sign-in.")
            msg = json.loads(raw)
            if "method" in msg and "id" in msg:
                # Deny interactive permissions, tools and approvals. A JSON-RPC
                # error is fail-closed even for new server request types.
                if msg["method"].endswith("/requestApproval"):
                    activity("denied")
                self.send({"id": msg["id"], "error": {"code": -32601, "message": "Unavailable in Studio"}})
                continue
            return msg

    def call(self, method, params):
        self.seq += 1
        self.send({"method": method, "params": params, "id": self.seq})
        while True:
            msg = self.receive()
            if msg.get("id") != self.seq:
                continue
            if "error" in msg:
                if method == "thread/resume":
                    if "active writer" in str(msg["error"].get("message", "")).lower():
                        raise ActiveWriter("Codex has an active writer for this session. Close the original session or continue in a native branch.")
                    raise TurnError("Codex could not resume the selected thread. Check local history and workspace access.")
                raise TurnError(f"Codex could not complete {method}. Check the CLI and your sign-in.")
            return msg["result"]

    def complete(self, sid, turn_id):
        answer = ""
        while True:
            msg = self.receive()
            params = msg.get("params", {})
            if params.get("threadId") != sid:
                continue
            if params.get("turnId") == turn_id:
                method = msg.get("method", "")
                if method == "item/agentMessage/delta":
                    activity("receiving")
                elif method in ("item/started", "item/completed"):
                    item = params.get("item", {})
                    kind = item.get("type")
                    if kind == "agentMessage" and method == "item/completed":
                        activity({"commentary": "commentary", "final_answer": "final"}.get(item.get("phase"), "activity"))
                    elif kind == "commandExecution":
                        if method == "item/started":
                            activity("command")
                        else:
                            activity("commandDone" if item.get("status") == "completed" else "commandFailed")
                    elif kind == "plan":
                        activity("plan")
                    else:
                        activity("activity")
                elif method == "thread/tokenUsage/updated":
                    activity("usage")
                elif method.startswith("item/"):
                    activity("activity")
            if msg.get("method") == "item/completed" and params.get("turnId") == turn_id:
                item = params["item"]
                if item.get("type") == "agentMessage" and item.get("phase") in (None, "final_answer"):
                    answer = item["text"]
            if msg.get("method") == "turn/completed" and params["turn"]["id"] == turn_id:
                turn = params["turn"]
                if turn["status"] != "completed":
                    raise TurnError("Codex did not complete this turn. Check your account and connection.")
                return answer


def codex(binary, cwd, sid, prompt, allow_reads, fork_if_busy):
    with child(codex_command(binary, cwd, allow_reads), cwd) as process:
        rpc = Codex(process)
        rpc.call("initialize", {"clientInfo": {"name": "research_studio", "version": "0.13"}})
        rpc.send({"method": "initialized", "params": {}})
        config = rpc.call("config/read", {"includeLayers": False, "cwd": str(cwd)})["config"]
        if any(v.get("enabled", True) for v in (config.get("mcp_servers") or {}).values()):
            raise TurnError("An external Codex tool is still enabled. Cannot start a read-only turn.")
        options = {"cwd": str(cwd), "approvalPolicy": "never", "sandbox": "read-only"}
        forked_from = None
        if sid:
            try:
                info = rpc.call("thread/resume", {**options, "threadId": sid, "excludeTurns": True})
            except ActiveWriter:
                if not fork_if_busy:
                    raise
                # The source belongs to another process. Let Codex branch
                # its own full history, then resume the durable child by ID.
                branch = rpc.call("thread/fork", {**options, "threadId": sid,
                                                    "ephemeral": False, "excludeTurns": True})
                forked_from, sid = sid, session_id(branch["thread"]["id"])
                if sid == forked_from:
                    raise TurnError("Codex did not create a separate branch.")
                info = rpc.call("thread/resume", {**options, "threadId": sid, "excludeTurns": True})
        else:
            info = rpc.call("thread/start", {**options, "ephemeral": False})
        actual = session_id(info["thread"]["id"])
        if (sid and actual != sid) or Path(info["cwd"]).resolve() != cwd:
            raise TurnError("Codex returned a different thread or workspace.")
        policy = info["sandbox"]
        if (info["approvalPolicy"] != "never" or policy.get("type") != "readOnly"
                or policy.get("networkAccess", False)):
            raise TurnError("Codex did not confirm the read-only sandbox.")
        activity("resumed" if sid else "opened")
        activity("sandbox")
        active = rpc.call("turn/start", {
            "threadId": actual, "cwd": str(cwd), "approvalPolicy": "never",
            "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
            "input": [{"type": "text", "text": prompt, "text_elements": []}],
        })
        activity("accepted")
        return actual, rpc.complete(actual, active["turn"]["id"]), forked_from


def claude(binary, cwd, sid, prompt):
    expected = sid or str(uuid.uuid4())
    args = [binary, "--print", "--output-format", "json", "--safe-mode", "--strict-mcp-config",
            "--permission-mode", "dontAsk", "--tools", "", "--disable-slash-commands",
            "--resume" if sid else "--session-id", expected]
    with child(args, cwd) as process:
        stdout, _ = process.communicate(prompt.encode())
        if process.returncode:
            raise TurnError("Claude Code could not complete the turn. Check sign-in, version and session availability.")
        reply = json.loads(stdout)
        if reply.get("is_error") or reply.get("subtype") != "success":
            raise TurnError("Claude Code did not return a completed answer.")
        if session_id(reply["session_id"]) != expected:
            raise TurnError("Claude Code returned a different session.")
        return expected, reply["result"]


class ACP:
    """A text-only ACP v1 client. Never expose a client filesystem or shell."""
    def __init__(self, process):
        self.process = process
        self.seq = 0

    def send(self, **envelope):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **envelope},
                                            ensure_ascii=False).encode() + b"\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.seq += 1
        self.send(id=self.seq, method=method, params=params)
        answer, size = [], 0
        while True:
            line = self.process.stdout.readline(4_000_000)
            if not line.endswith(b"\n"):
                raise TurnError("Copilot stopped. Check the installed Copilot CLI and your sign-in.")
            msg = json.loads(line)
            if msg.get("jsonrpc") != "2.0":
                raise TurnError("The agent returned an invalid ACP response.")
            event = msg.get("method")
            if event and "id" in msg:
                if event == "session/request_permission":
                    self.send(id=msg["id"], result={"outcome": {"outcome": "cancelled"}})
                else:
                    self.send(id=msg["id"], error={"code": -32601, "message": "Unavailable in Studio"})
                continue
            if event:
                data = msg.get("params", {})
                # session/load streams the entire past transcript. Never
                # mistake replayed chunks or reasoning for the current answer.
                if (event == "session/update" and method == "session/prompt"
                        and data.get("sessionId") == params["sessionId"]):
                    update = data["update"]
                    if update.get("sessionUpdate") == "agent_message_chunk":
                        block = update["content"]
                        if block["type"] == "text":
                            size += len(block["text"])
                            if size > 64000 or len(answer) >= 64000:
                                raise TurnError("The ACP answer exceeded the Studio limit.")
                            activity("receiving")
                            answer.append(block["text"])
                continue
            if msg.get("id") != self.seq:
                continue
            if "error" in msg:
                if msg["error"].get("code") == -32000:
                    raise TurnError("Sign in with copilot login in Terminal, then retry.")
                if method == "session/load":
                    raise TurnError("Copilot could not reload the original conversation. Check its ID and workspace.")
                raise TurnError("Copilot could not complete " + method + ". Check your CLI version and sign-in.")
            result = msg["result"]
            if method == "session/prompt":
                if result.get("stopReason") != "end_turn":
                    raise TurnError("The Copilot turn did not finish. The partial response was discarded.")
                return "".join(answer)
            return result

    def turn(self, cwd, sid, prompt):
        hello = self.call("initialize", {
            "protocolVersion": 1, "clientCapabilities": {},
            "clientInfo": {"name": "research-studio", "version": "0.14"},
        })
        if hello.get("protocolVersion") != 1:
            raise TurnError("This agent does not support ACP v1.")
        context = {"cwd": str(cwd), "mcpServers": []}
        if sid:
            if hello.get("agentCapabilities", {}).get("loadSession") is not True:
                raise TurnError("This ACP agent cannot reload conversations. Update Copilot CLI to continue.")
            loaded = self.call("session/load", {**context, "sessionId": sid})
            if loaded.get("sessionId", sid) != sid:
                raise TurnError("Copilot returned a different conversation.")
        else:
            sid = session_id(self.call("session/new", context)["sessionId"])
        answer = self.call("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": prompt}]})
        return sid, answer


def copilot(binary, cwd, sid, prompt):
    # Keep the equals sign. Copilot treats a bare --available-tools as
    # the default tool set. The explicit empty value disables every tool.
    if prompt.lstrip().startswith("/"):
        raise TurnError("Enter a research question without a Copilot slash command.")
    args = [binary, "--acp", "--stdio", "--no-auto-update", "--no-custom-instructions",
            "--disable-builtin-mcps", "--disable-client-telemetry", "--no-ask-user",
            "--available-tools=", "--deny-tool=shell,write,read,url"]
    with child(args, cwd) as process:
        return ACP(process).turn(cwd, sid, prompt)


def run(request):
    provider = request["provider"]
    prompt = request["prompt"]
    if (provider not in ("codex", "claude", "copilot") or not isinstance(prompt, str) or not prompt.strip()
            or len(prompt) > 128_000):
        raise TurnError("Choose Codex, Claude Code or Copilot and a question of up to 128,000 characters.")
    sid = request.get("sessionId")
    if sid is not None:
        sid = session_id(sid)
    cwd = Path(request["cwd"])
    if not cwd.is_absolute() or not cwd.is_dir():
        raise TurnError("The original workspace is unavailable. Reconnect its folder before continuing.")
    cwd = cwd.resolve(strict=True)
    binary = request.get("executable") or shutil.which(provider)
    if not binary or not Path(binary).is_absolute() or Path(binary).name != provider:
        raise TurnError("Install the selected agent CLI and sign in.")
    forked_from = None
    if provider == "codex":
        sid, text, forked_from = codex(binary, cwd, sid, prompt,
                                       bool(sid and request.get("allowReads") is True),
                                       request.get("forkIfBusy") is True)
    elif provider == "copilot":
        sid, text = copilot(binary, cwd, sid, prompt)
    else:
        sid, text = claude(binary, cwd, sid, prompt)
    if not isinstance(text, str) or not text.strip() or len(text) > 64_000:
        raise TurnError("The agent returned no answer or an answer longer than 64,000 characters.")
    result = {"provider": provider, "sessionId": sid, "text": text.strip()}
    if forked_from:
        result["forkedFrom"] = forked_from
    return result


def review_timeout(request):
    # Only fresh, read-only supervisor turns may extend the ordinary five minutes.
    seconds = request.get("reviewSeconds")
    if (type(seconds) is int and 1 <= seconds <= 600 and not request.get("sessionId")
            and not request.get("allowReads")):
        return seconds
    return 300


def stop(signum, frame):
    raise TurnError("The native agent timed out." if signum == signal.SIGALRM else "Turn stopped.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGALRM, stop)
    signal.alarm(300)
    try:
        request = json.loads(sys.stdin.buffer.read(2_000_000))
        signal.alarm(review_timeout(request))
        result = run(request)
    except Exception as exc:
        print(json.dumps({"error": str(exc) if isinstance(exc, TurnError) else
                          "Native turn failed. Check your CLI version, workspace and account."}))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))
