"""Opt-in provider test. Only sends the synthetic example below. Uses three stages."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from urllib.request import urlopen, Request
from server import make_server
from lab_access import issue


def check(base, lead, root, harness, model):
    def call(route, data=None):
        req = Request(
            base + "/api/" + route,
            headers={
                "Authorization": "Bearer " + lead,
                "Content-Type": "application/json",
            },
            data=json.dumps(data).encode() if data is not None else None,
        )
        with urlopen(req, timeout=12) as r:
            return json.load(r)

    with urlopen(base + "/agent.pyz", timeout=10) as r:
        agent = root / "agent.pyz"
        agent.write_bytes(r.read())
    brief = dict(
        objective="Does this pilot support a claim that the new process reduces average time? Check the arithmetic and what can be inferred.",
        context="Synthetic, nonrandomized pilot, separate cohorts. Minutes per observation. Baseline: 10, 20, 30. Candidate: 8, 16, 24.",
        max_steps=1,
        budget=3,
        timeout=150,
        model=model,
    )
    oid = call("objectives", brief)["id"]
    keys = []
    try:
        for name, stages in [
            ("Analyst", ["plan", "execute"]),
            ("Reviewer", ["verify"]),
        ]:
            key = call(
                "agent-keys",
                dict(
                    name=name,
                    model=model,
                    harness=harness,
                    stages=stages,
                    objective_id=oid,
                ),
            )
            keys.append(key)
            cmd = [
                sys.executable,
                str(agent),
                "--url",
                base,
                "--name",
                name,
                "--stages",
                ",".join(stages),
                "--harness",
                harness,
                "--model",
                model,
                "--limit",
                str(len(stages)),
                "--timeout",
                "150",
                "--allow-external",
            ]

            def run(*extra):
                subprocess.run(
                    [*cmd, *extra],
                    cwd=root,
                    env=dict(os.environ, RESEARCH_OS_TOKEN=key["token"]),
                    check=True,
                    timeout=360,
                )

            run("--doctor")
            run()
        result = next(o for o in call("objectives") if o["id"] == oid)
        assert result["status"] == "completed" and len(result["results"]) == 1
        assert result["attempts"][0]["actor_id"] != result["attempts"][-1]["actor_id"]
        assert any(
            n["id"] == f"objective:{oid}:verification"
            for n in call("knowledge")["nodes"]
        )
        print(result["verification"])
    finally:
        for k in keys:
            call(f"agent-keys/{k['id']}/revoke", {})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", choices=["codex", "claude"], required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        db = d + "/test.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            check(
                f"http://127.0.0.1:{srv.server_port}",
                issue(db, "demo", "Professor", "lead"),
                Path(d),
                args.harness,
                args.model,
            )
