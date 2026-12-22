"""Opt-in macOS check. Installs and removes a temporary login agent, uses Docker.
No model calls. Run from a trusted checkout. Only the local board is used by main.
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

import pairing
from lab_access import issue
from server import make_server
from worker import NoRedirect

SCRIPT = """from pathlib import Path
import os
assert os.getuid() == 65534 and "RESEARCH_OS_TOKEN" not in os.environ
assert not Path('/var/run/docker.sock').exists()
n = int(Path('limit.txt').read_text())
rows = ['n,odd_sum,square']
for i in range(1,n+1):
    total = sum(range(1,2*i,2))
    assert total == i*i
    rows.append(f'{i},{total},{i*i}')
Path('output/squares.csv').write_text('\\n'.join(rows)+'\\n')
print(f'{n} cases passed')
"""


def connect(base, member, root, title, harness="codex", model="gpt-6.3-astra"):
    client = build_opener(ProxyHandler({}), NoRedirect())
    agent = root / "agent.pyz"
    agent.write_bytes(client.open(base + "/agent.pyz", timeout=15).read())
    with (
        zipfile.ZipFile(agent) as z,
        zipfile.ZipFile(io.BytesIO(pairing.runner())) as src,
    ):
        assert z.namelist() == src.namelist() and all(
            z.read(n) == src.read(n) for n in src.namelist()
        )

    def api(path="", body=None):
        req = Request(
            base + "/api/sessions" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": "Bearer " + member,
                "Content-Type": "application/json",
            },
        )
        with client.open(req, timeout=15) as res:
            return json.load(res)

    sid = api(
        "",
        dict(
            title=title,
            harness=harness,
            model=model,
        ),
    )["id"]
    print("Session", sid, flush=True)

    def post(action, **body):
        return api(f"/{sid}/{action}", body)

    def command(mode, *extra, secret=None):
        env = os.environ.copy()
        env.pop("RESEARCH_OS_TOKEN", None)
        if secret:
            env["RESEARCH_OS_TOKEN"] = secret
        return subprocess.check_output(
            [
                sys.executable,
                "-I",
                str(agent),
                "--url",
                base,
                "--session",
                str(sid),
                "--companion",
                mode,
                *extra,
            ],
            env=env,
            text=True,
            timeout=30,
        )

    assert not json.loads(command("status"))["installed"]
    return sid, api, post, command


def exercise(base, member, root):
    sid, api, post, command = connect(
        base, member, root, "Demo · Reproducing the odd-number experiment"
    )

    def complete(rid):
        for _ in range(55):
            run = api(f"/{sid}/experiment/{rid}")
            if run["status"] == "completed":
                result = run["result"]
                assert result["stdout"] == "24 cases passed\n"
                assert result["files"][0]["content"].endswith("24,576,576\n")
                print(
                    "Experiment",
                    rid,
                    result["platform"],
                    result["files"][0]["sha256"],
                    flush=True,
                )
                return run
            assert run["status"] in ("queued", "running"), run["error"]
            time.sleep(1)
        raise TimeoutError(command("status"))

    post("file", name="limit.txt", content="24")
    first = post("experiment", script=SCRIPT, files=["limit.txt"])
    token = post("key", persistent=True)["token"]
    try:
        command(
            "install",
            "--harness",
            "codex",
            "--model",
            "gpt-6.3-astra",
            "--allow-external",
            "--allow-experiments",
            secret=token,
        )
        a = complete(first["id"])
        post("file", name="limit.txt", content="99")
        b = complete(post("replay", id=a["id"])["id"])
        assert b["match"] and b["inputs"] == a["inputs"]
        post("import", id=a["id"])
        session = next(s for s in api()["sessions"] if s["id"] == sid)
        assert any(f["name"] == f"run-{a['id']}-squares.csv" for f in session["files"])
        print("Replay matched, imported artifacts.", flush=True)
    finally:
        try:
            command("uninstall")
            assert not json.loads(command("status"))["installed"]
        finally:
            post("disconnect")
        print("Temporary companion removed and key revoked.", flush=True)
    return sid


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        db = root / "lab.db"
        member = issue(db, "demo", "Tester", "lead")
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                exercise(f"http://127.0.0.1:{srv.server_port}", member, root)
            finally:
                srv.shutdown()
