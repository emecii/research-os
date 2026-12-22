"""Opt-in macOS integration. Uses three real CLI calls and two Docker runs."""

import json
import tempfile
import threading
import time
from pathlib import Path

from checks.desktop_experiment import connect
from lab_access import issue
from server import make_server

APPROVAL = dict(
    goal="Find the smallest positive integer n for which the sum of squares from 1 to n reaches the threshold in target.txt. First use an experiment with a coarse grid of multiples of 10 to find a bracket. Inspect the result, then propose a second experiment searching that bracket at unit resolution.",
    criteria="Use two separate Python runs. Print the bracket in the first. In the second print the first crossing and its predecessor with their exact sums, and save those rows to output/boundary.csv. Finish by reporting both experiment IDs, the bracket, the two sums and why the crossing is minimal.",
    files=["target.txt"],
    max_runs=2,
    max_calls=3,
    max_seconds=300,
)


def exercise(base, member, root, harness="codex"):
    model = {"codex": "gpt-6.3-astra", "claude": "sonnet"}[harness]
    sid, api, post, command = connect(
        base, member, root, "Demo · Autonomous threshold search", harness, model
    )
    post("file", name="target.txt", content="1000")
    post("file", name="excluded.txt", content="OMITTED-CANARY-832")
    key = post("key")["token"]
    try:
        command(
            "install",
            "--harness",
            harness,
            "--model",
            model,
            "--allow-external",
            "--allow-experiments",
            "--allow-autonomy",
            secret=key,
        )
        post("loop-start", **APPROVAL)
        previous = None
        end = time.monotonic() + 310
        while time.monotonic() < end:
            loop = api(f"/{sid}/loop-history")["loops"][0]
            state = (loop["status"], loop["calls"], loop["runs"])
            if state != previous:
                print(state, flush=True)
                previous = state
            assert loop["calls"] <= 3 and loop["runs"] <= 2
            if not loop["active"]:
                break
            time.sleep(2)
        print(loop["reason"][:800], flush=True)
        assert state == ("completed", 3, 2)
        ids = [h["run_id"] for h in loop["history"] if h["kind"] == "result"]
        assert len(set(ids)) == 2
        runs = [api(f"/{sid}/experiment/{i}") for i in ids]
        assert all(
            r["status"] == "completed"
            and r["inputs"] == [dict(name="target.txt", content="1000")]
            and r["loop_id"] == loop["id"]
            for r in runs
        )
        assert "OMITTED-CANARY" not in json.dumps([runs, loop])
        csv = next(
            f for f in runs[-1]["result"]["files"] if f["name"] == "boundary.csv"
        )
        assert all(
            str(sum(k * k for k in range(1, n + 1))) in csv["content"] for n in (13, 14)
        )
        print("Verified", ids, csv["sha256"], flush=True)
    finally:
        try:
            command("uninstall")
            assert not json.loads(command("status"))["installed"]
        finally:
            post("disconnect")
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
