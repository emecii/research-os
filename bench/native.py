import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .lab import brief, save
from .providers import command, parse


def args(claude, data, out, deadline):
    script = Path(__file__).with_name("lab_tool.py").resolve()
    params = [str(script), str(data.resolve()), str(out.resolve()), str(deadline)]
    config = {"command": sys.executable, "args": params}
    cmd = command(claude)
    if claude:
        cmd.remove("--safe-mode")
        cmd.extend(
            [
                "--setting-sources",
                "",
                "--settings",
                '{"disableAllHooks":true}',
                "--mcp-config",
                json.dumps({"mcpServers": {"bench": config}}),
                "--allowedTools",
                "mcp__bench__experiment",
            ]
        )
    else:
        cmd = cmd[:-1] + [
            "-c",
            'mcp_servers.bench.tools.experiment.approval_mode="approve"',
            "-c",
            "mcp_servers.bench.command=" + json.dumps(sys.executable),
            "-c",
            "mcp_servers.bench.args=" + json.dumps(params),
            "-c",
            "mcp_servers.bench.tool_timeout_sec=150",
            "-",
        ]
    return cmd


def native(data, root, claude, deadline):
    prompt = (
        brief(data)
        + """
Use the connected bench experiment MCP tool to test a strong initial solution, inspect its returned validation scores, then test improvements. Use two or three calls total. Each submission must be self contained. Only this tool can run experiments. Do not simulate results. End with a short conclusion. If the tool is genuinely missing, return just one Python code block defining forecast."""
    )
    (root / "prompt.txt").write_text(prompt)
    with tempfile.TemporaryDirectory() as cwd:
        with subprocess.Popen(
            args(claude, data, root, deadline),
            cwd=cwd,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        ) as proc:
            try:
                out, err = proc.communicate(
                    prompt, timeout=max(1, deadline - time.time())
                )
            except BaseException:
                os.killpg(proc.pid, signal.SIGKILL)
                raise
        if proc.returncode:
            raise RuntimeError((err or out)[-350:])
    if not claude:
        events = [json.loads(s) for s in out.splitlines() if s]
        tools = [
            e["item"]
            for e in events
            if e["type"] == "item.completed" and e["item"]["type"] == "mcp_tool_call"
        ]
        if any(t["server"] != "bench" or t["tool"] != "experiment" for t in tools):
            raise RuntimeError("Unexpected tool")
        out = "\n".join(
            json.dumps(e)
            for e in events
            if e.get("item", {}).get("type") != "mcp_tool_call"
        )
    answer, usage = parse(out, claude)
    save(root / "usage.json", usage)
    (root / "answer.txt").write_text(answer)
    return usage
