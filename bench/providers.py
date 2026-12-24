"""Non-interactive model calls. Never expose the repo or test file as a tool."""

import json
import os
import signal
import subprocess
import tempfile

MODEL = "gpt-6.3-astra"


def command(claude):
    if claude:
        return [
            "claude",
            "-p",
            "--model",
            "opus",
            "--effort",
            "medium",
            "--no-session-persistence",
            "--safe-mode",
            "--strict-mcp-config",
            "--permission-mode",
            "dontAsk",
            "--tools",
            "",
            "--disable-slash-commands",
            "--output-format",
            "json",
        ]
    args = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--json",
        "--sandbox",
        "read-only",
        "-m",
        MODEL,
        "-c",
        'model_reasoning_effort="medium"',
        "-c",
        'web_search="disabled"',
    ]
    for f in (
        "hooks",
        "plugins",
        "multi_agent",
        "apps",
        "browser_use",
        "computer_use",
        "shell_snapshot",
        "multi_agent_v2",
        "code_mode",
        "shell_tool",
        "unified_exec",
    ):
        args += ["--disable", f]
    return args + ["-"]


def parse(raw, claude):
    if claude:
        d = json.loads(raw)
        u = d["usage"]
        cached = u.get("cache_read_input_tokens", 0)
        inp = u["input_tokens"] + u.get("cache_creation_input_tokens", 0) + cached
        model = ",".join(d["modelUsage"])
        answer = d["result"]
        if d.get("is_error"):
            raise RuntimeError("Claude turn failed")
    else:
        events = [json.loads(s) for s in raw.splitlines() if s.strip()]
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        u = next(e["usage"] for e in events if e["type"] == "turn.completed")
        if any(
            i["type"] not in ("agent_message", "reasoning", "todo_list") for i in items
        ):
            raise RuntimeError("Unexpected tool call")
        answer = [i["text"] for i in items if i["type"] == "agent_message"][-1]
        model = MODEL
        cached = u["cached_input_tokens"]
        inp = u["input_tokens"]
    return answer, {
        "model": model,
        "tokens": inp + u["output_tokens"],
        "cached": cached,
        "output_tokens": u["output_tokens"],
        "input_tokens": inp,
    }


def ask(prompt, claude, timeout):
    with tempfile.TemporaryDirectory(prefix="research-bench-") as cwd:
        with subprocess.Popen(
            command(claude),
            cwd=cwd,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        ) as p:
            try:
                out, err = p.communicate(prompt, timeout=timeout)
            except BaseException:
                os.killpg(p.pid, signal.SIGKILL)
                raise
        if p.returncode:
            raise RuntimeError(
                "Provider exit " + str(p.returncode) + ": " + (err or out)[-350:]
            )
        return parse(out, claude)
