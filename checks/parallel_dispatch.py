"""Run a shared-mode HTTP study with five scoped workers on a temporary board.

From the repo root run PYTHONPATH=. python3 checks/parallel_dispatch.py.
For an isolated deployed test project, call exercise(url, lead_token) from Python.
"""

import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import node
from lab_access import issue
from server import make_server


@contextmanager
def as_worker(token):
    previous = node._prompted_token.set(token)
    try:
        yield
    finally:
        node._prompted_token.reset(previous)


def exercise(url, token, interval=0.18):
    """Create one real objective. Throttle remote traffic and revoke test keys."""
    original = node._request
    pace = threading.Lock()
    last = 0

    def request(*args, **kwargs):
        nonlocal last
        with pace:
            time.sleep(max(0, last + interval - time.monotonic()))
            last = time.monotonic()
        return original(*args, **kwargs)

    def lead(route, body=None):
        with as_worker(token):
            return request(url, route, body)

    objective = lead("objectives", dict(
        objective="Compare the average latency. Is it robust to outliers?",
        context="Baseline: 4,5,6\nCandidate: 1,2,20",
        parallel=True, model="cpu", max_steps=3, budget=5, timeout=90,
    ))
    oid = objective["id"]
    cleanup = ExitStack()

    def read():
        return next(row for row in lead("objectives") if row["id"] == oid)

    def connect(name, stage):
        spec = dict(name=name, stages=[stage], model="cpu", harness="cpu")
        key = lead("agent-keys", dict(spec, objective_id=oid))
        cleanup.callback(lead, f"agent-keys/{key['id']}/revoke", {})
        with as_worker(key["token"]):
            session = request(url, "workers/register", dict(spec, parallel_capable=True))
        args = SimpleNamespace(**spec, url=url, timeout=60, executable=None)
        return key["token"], session, args

    def work(worker):
        credential, session, args = worker
        with as_worker(credential):
            job = node.post(url, "poll", session)["job"]
            assert job and job["stage"] == args.stages[0] and job["objective_id"] == oid
            node.execute(args, session, job)

    # The three workers actually execute via the production runner. Delay only
    # delivery of the responses so even fast arithmetic returns in reverse order.
    ready = threading.Barrier(4, timeout=20)
    release = {}
    posted = {}
    raw_post = node.post

    def ordered_post(url, action, data):
        if action == "submit":
            wid = data["id"]
            ready.wait()
            if not release[wid].wait(20):
                raise TimeoutError("Timed out waiting to submit step")
            result = raw_post(url, action, data)
            posted[wid].set()
            return result
        return raw_post(url, action, data)

    with cleanup:
        with patch.object(node, "_request", request):
            work(connect("Planner", "plan"))
            workers = [connect(f"Contributor {i + 1}", "execute") for i in range(3)]
            verifier = connect("Independent verifier", "verify")
            for _, session, _ in workers:
                release[session["id"]] = threading.Event()
                posted[session["id"]] = threading.Event()
            with patch.object(node, "post", ordered_post), ThreadPoolExecutor(3) as pool:
                futures = [pool.submit(work, w) for w in workers]
                try:
                    ready.wait()
                    row = read()
                    active = {a["index"]: a["worker_id"] for a in row["active_jobs"]}
                    assert set(active) == {0, 1, 2} and set(active.values()) == set(release)
                    assert row["dependencies"] == [[], [], []]
                    print(f"Objective {oid}, concurrent step to worker mapping {active}")
                    for index in (2, 1, 0):
                        wid = active[index]
                        release[wid].set()
                        assert posted[wid].wait(12)
                        row = read()
                        assert [i for i, r in enumerate(row["step_results"]) if r] == list(range(index, 3))
                        assert row["status"] == ("executing" if index else "verifying")
                finally:
                    ready.abort()
                    for gate in release.values():
                        gate.set()
                    for future in futures:
                        future.result()
            work(verifier)
            row = read()
            assert row["status"] == "completed" and row["used"] == 5
            assert row["results"] == row["step_results"]
            assert row["verification"]["verdict"] == "supported"
            assert len({a["actor_id"] for a in row["attempts"]}) == 5
            print("Three overlapping contributors, reverse delivery and independent verification passed.")
            return row


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "board.db"
        token = issue(db, "parallel", "Professor", "lead")
        with make_server(0, db, shared=True) as board:
            threading.Thread(target=board.serve_forever, daemon=True).start()
            try:
                exercise(f"http://127.0.0.1:{board.server_port}", token, interval=0)
            finally:
                board.shutdown()
