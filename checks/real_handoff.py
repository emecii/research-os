"""Opt-in synthetic proof handoff. Calls both signed-in CLIs, one turn each."""

import json, os, subprocess, sys, tempfile, threading
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from server import make_server
from lab_access import issue
from worker import NoRedirect


def exercise(base, professor, peer, root):
    http = build_opener(ProxyHandler({}), NoRedirect())

    def call(who, route="sessions", data=None):
        req = Request(
            base + "/api/" + route,
            data=json.dumps(data).encode() if data is not None else None,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + who,
            },
        )
        with http.open(req, timeout=15) as res:
            return json.load(res)

    agent = root / "agent.pyz"
    with http.open(base + "/agent.pyz", timeout=15) as res:
        agent.write_bytes(res.read())

    def turn(user, s):
        path = f"sessions/{s['id']}/"
        k = call(user, path + "key", {})
        try:
            cmd = [
                sys.executable,
                "-I",
                str(agent),
                "--session",
                str(s["id"]),
                "--url",
                base,
                "--model",
                s["model"],
                "--harness",
                s["harness"],
                "--allow-external",
                "--limit",
                "1",
                "--timeout",
                "180",
            ]
            subprocess.run(
                cmd,
                env={**os.environ, "RESEARCH_OS_TOKEN": k["token"]},
                cwd=root,
                check=True,
                timeout=220,
            )
        finally:
            call(user, path + "disconnect", {})
        s = next(r for r in call(user)["sessions"] if r["id"] == s["id"])
        assert s["status"] == "idle" and s["messages"][-1]["role"] == "assistant"
        print(s["messages"][-1]["text"][:600], flush=True)
        return s

    s = call(
        professor,
        "sessions",
        dict(
            title="Demo · A square from odd numbers · N = 4",
            harness="codex",
            model="gpt-6.3-astra",
            prompt="Prove the first four positive odd numbers sum to a square by building a square in layers. Describe the four layers and identify the invariant to generalize. Under 110 words.",
        ),
    )
    s = turn(professor, s)
    path = f"sessions/{s['id']}/"
    call(
        professor, path + "file", dict(name="private.md", content="PRIVATE-CANARY-5582")
    )
    call(
        professor,
        path + "file",
        dict(name="layers.txt", content="Layer sizes 1,3,5,7. Reference tag LIME-432."),
    )
    selected = dict(
        session_id=s["id"],
        message_ids=[m["id"] for m in s["messages"]],
        files=["layers.txt"],
        title="From four layers to a proof for all N",
        criteria="Prove the identity for every positive integer N and state the base case.",
    )
    draft = call(professor, "handoffs/draft", selected)
    cp = call(
        professor,
        "handoffs/checkpoints",
        dict(selected, markdown=draft["markdown"], source_digest=draft["digest"]),
    )
    member = next(m for m in call(professor)["members"] if m["id"] == peer[0])
    user = peer[1]
    h = call(
        professor, "handoffs", dict(checkpoint_id=cp["id"], assignee_id=member["id"])
    )
    assert "PRIVATE-CANARY-5582" not in json.dumps(call(user))
    target = f"handoffs/{h['id']}/"
    branch = call(
        user,
        target + "continue",
        dict(
            harness="claude",
            model="sonnet",
            prompt="Continue the shared proof from research.md. Include the exact reference tag from layers.txt. Prove the general identity by induction. Under 160 words.",
        ),
    )
    assert branch["parent"]["digest"] == cp["digest"]
    branch = turn(user, branch)
    result = branch["messages"][-1]["text"]
    assert "LIME-432" in result and "PRIVATE-CANARY" not in result
    h = call(
        user, target + "submit", dict(session_id=branch["id"], summary=result, files=[])
    )
    print("Review ready", s["id"], branch["id"], h["id"], flush=True)
    return s["id"], branch["id"], h["id"], h["contributions"][0]["id"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        db = d + "/board.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            exercise(
                f"http://127.0.0.1:{srv.server_port}",
                issue(db, "lab", "Professor", "lead"),
                (2, issue(db, "lab", "Collaborator", "researcher")),
                Path(d),
            )
