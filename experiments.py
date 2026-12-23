"""Immutable input snapshots and owner-scoped experiment receipts."""

import hashlib
import json
import re
import secrets
import time

import sessions
from lab_access import Problem, digest
from sandbox_run import IMAGE


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS experiments(
        id INTEGER PRIMARY KEY, session INTEGER NOT NULL, created REAL NOT NULL,
        status TEXT NOT NULL, replay INTEGER, worker INTEGER, lease BLOB, deadline REAL,
        source TEXT NOT NULL, result TEXT, matched INTEGER, error TEXT DEFAULT '')""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS experiments_by_session ON experiments(session,id)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS experiment_presence(
        session INTEGER PRIMARY KEY, worker INTEGER, seen REAL)""")


def expire(db, sid):
    for rid, worker, deadline in db.execute(
        "SELECT id,worker,deadline FROM experiments WHERE session=? AND status='running'",
        (sid,),
    ).fetchall():
        if deadline <= time.time() or not sessions._valid_worker(db, worker):
            db.execute(
                "UPDATE experiments SET status='failed',lease=NULL,error='Runner disconnected. Replay to try again.' WHERE id=?",
                (rid,),
            )


def decorate(db, row):
    schema(db)
    sid = row["id"]
    expire(db, sid)
    presence = db.execute(
        "SELECT worker FROM experiment_presence WHERE session=? AND seen>?",
        (sid, time.time() - 30),
    ).fetchone()
    row["experiment_connected"] = bool(
        presence and sessions._valid_worker(db, presence[0])
    )
    row["experiments"] = [
        dict(
            id=i,
            status=s,
            created_at=t,
            replay_of=r,
            match=None if m is None else bool(m),
            exit_code=c,
            error=e,
        )
        for i, s, t, r, m, c, e in db.execute(
            """SELECT id,status,created,replay,matched,json_extract(result,'$.exit_code'),error
        FROM experiments WHERE session=? ORDER BY id DESC""",
            (sid,),
        )
    ]


def detail(db, sid, rid):
    if type(rid) != int or not 0 < rid < 2**63:
        raise Problem(400, "Invalid run ID")
    hit = db.execute(
        "SELECT status,created,replay,source,result,matched,error FROM experiments WHERE session=? AND id=?",
        (sid, rid),
    ).fetchone()
    if not hit:
        raise Problem(404, "Run not found")
    s, t, r, source, result, m, e = hit
    return dict(
        id=rid,
        status=s,
        created_at=t,
        replay_of=r,
        match=None if m is None else bool(m),
        error=e,
        **json.loads(source),
        result=json.loads(result) if result else None,
    )


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def snapshot(row, data):
    script = sessions._text(data.get("script"), "script")
    chosen = data.get("files", [])
    files = {f["name"]: f for f in row["files"]}
    if not isinstance(chosen, list) or any(
        not isinstance(n, str)
        or n not in files
        or n.casefold() in ("experiment.py", "output")
        for n in chosen
    ):
        raise Problem(400, "Choose existing files other than experiment.py and output")
    inputs = sessions.validate_files(
        [dict(name="experiment.py", content=script)] + [files[n] for n in chosen]
    )[1:]
    return dict(
        script=script,
        inputs=inputs,
        script_sha256=sha(script),
        input_sha256={f["name"]: sha(f["content"]) for f in inputs},
        image_digest=IMAGE,
        timeout=20,
    )


def owner(db, actor, sid, action, data):
    sessions._member(actor)
    row = sessions.owned(db, actor, sid)
    schema(db)
    expire(db, sid)
    if action.startswith("experiment/") and data is None:
        return detail(db, sid, int(action.split("/")[1]))
    import research_loop as loops

    if loops.active(row):
        raise Problem(409, "Stop the autonomous loop before changing experiments")
    if not isinstance(data, dict):
        raise Problem(400, "Expected a run request")
    parent = None
    if action == "experiment" and set(data) <= {"script", "files"}:
        source = snapshot(row, data)
    elif set(data) == {"id"} or (
        action == "import" and set(data) == {"id", "include_inputs"}
    ):
        include_inputs = data.get("include_inputs", False)
        if type(include_inputs) is not bool:
            raise Problem(400, "Expected include_inputs to be true or false")
        run = detail(db, sid, data["id"])
        parent = run["id"]
        if action == "cancel-experiment" and run["status"] in ("queued", "running"):
            db.execute(
                "UPDATE experiments SET status='cancelled',lease=NULL WHERE id=?",
                (parent,),
            )
            return {"ok": True}
        if action == "import" and run["status"] == "completed":
            if row["status"] in ("queued", "running"):
                raise Problem(409, "Wait for the current conversation turn to finish")
            result = run["result"]
            prefix = f"run-{parent}-"
            manifest = {
                k: v for k, v in run.items() if k not in ("script", "inputs", "result")
            }
            manifest["result"] = {
                **result,
                "files": [
                    {k: f[k] for k in ("name", "sha256")} for f in result["files"]
                ],
            }
            if include_inputs:
                manifest["inputs"] = run["inputs"]
            manifest_content = json.dumps(manifest, ensure_ascii=False, indent=2)
            if include_inputs and len(manifest_content) > sessions.MAX_TEXT:
                raise Problem(
                    413,
                    "The manifest with frozen inputs exceeds 64,000 characters. "
                    "Download the run record or import without frozen inputs.",
                )
            additions = [
                dict(
                    name=f"run-{parent}.json",
                    content=manifest_content,
                ),
                dict(name=f"run-{parent}.py", content=run["script"]),
            ]
            additions.extend(
                dict(name=prefix + f["name"], content=f["content"])
                for f in result["files"]
            )
            if {f["name"] for f in additions} & {f["name"] for f in row["files"]}:
                raise Problem(409, "A run file already exists in this workspace")
            if include_inputs and (
                len(row["files"]) + len(additions) > sessions.MAX_FILES
                or sum(len(f["content"]) for f in [*row["files"], *additions])
                > sessions.MAX_WORKSPACE
            ):
                raise Problem(
                    413,
                    "This import with frozen inputs exceeds the workspace file limit. "
                    "Download the run record or free up workspace space.",
                )
            sessions._merge_files(row, additions)
            sessions.save(db, row)
            return {"ok": True}
        if action != "replay" or run["status"] in ("queued", "running"):
            raise Problem(409, "Action unavailable for this run")
        source = {
            k: run[k]
            for k in (
                "script",
                "inputs",
                "script_sha256",
                "input_sha256",
                "image_digest",
                "timeout",
            )
        }
    else:
        raise Problem(400, "Invalid experiment fields")
    if db.execute(
        "SELECT 1 FROM experiments WHERE session=? AND status IN ('queued','running')",
        (sid,),
    ).fetchone():
        raise Problem(409, "Finish or cancel the current experiment first")
    rid = db.execute(
        "INSERT INTO experiments(session,created,status,replay,source) VALUES(?,?,'queued',?,?)",
        (sid, time.time(), parent, json.dumps(source)),
    ).lastrowid
    return detail(db, sid, rid)


def validate(result):
    if not isinstance(result, dict) or set(result) != {
        "image_digest",
        "image_id",
        "platform",
        "stdout",
        "stderr",
        "duration_ms",
        "exit_code",
        "files",
    }:
        raise Problem(400, "Expected an experiment receipt")
    if (
        result["image_digest"] != IMAGE
        or not re.fullmatch(
            "sha256:[a-f0-9]{64}", sessions._text(result["image_id"], "image id", 80)
        )
        or not re.fullmatch(
            "linux/[a-zA-Z0-9_.-]+", sessions._text(result["platform"], "platform", 64)
        )
        or type(result["exit_code"]) != int
        or not -127 <= result["exit_code"] <= 255
        or type(result["duration_ms"]) != int
        or not 0 <= result["duration_ms"] <= 180000
    ):
        raise Problem(400, "Invalid experiment metadata")
    for k in ("stdout", "stderr"):
        sessions._text(result[k], k, 16000, blank=True)
    outputs = result["files"]
    if not isinstance(outputs, list) or len(outputs) > 8:
        raise Problem(400, "Invalid output list")
    clean = []
    for f in outputs:
        if (
            not isinstance(f, dict)
            or set(f) != {"content", "name", "sha256"}
            or sha(sessions._text(f["content"], "output", 32000, blank=True))
            != f["sha256"]
        ):
            raise Problem(400, "Invalid artifact hash")
        clean.append(dict(name=f["name"], content=f["content"]))
    sessions.validate_files(clean)
    if sum(len(f["content"].encode()) for f in clean) > 32000:
        raise Problem(413, "Outputs too large")
    return {**result, "files": sorted(outputs, key=lambda f: f["name"])}


def agent(db, actor, sid, action, data, row):
    schema(db)
    expire(db, sid)
    now = time.time()
    worker = actor["id"]
    sessions._seen(db, sid, worker, now)
    db.execute(
        "INSERT OR REPLACE INTO experiment_presence VALUES(?,?,?)", (sid, worker, now)
    )
    if action == "experiment-poll":
        hit = db.execute(
            "SELECT id,source FROM experiments WHERE session=? AND status='queued'",
            (sid,),
        ).fetchone()
        if not hit:
            return {"job": None}
        rid, source = hit
        source = json.loads(source)
        if source.get("autonomous"):
            import research_loop as loops

            if (
                not data.get("autonomy")
                or not loops.active(row)
                or row["loop"]["id"] != source["loop_id"]
            ):
                return {"job": None}
            source["timeout"] = loops.timeout(row, 20)
            db.execute(
                "UPDATE experiments SET source=? WHERE id=?", (json.dumps(source), rid)
            )
        key = secrets.token_urlsafe(32)
        db.execute(
            "UPDATE experiments SET worker=?,lease=?,deadline=?,status='running' WHERE id=?",
            (worker, digest(key), now + 90, rid),
        )
        return {"job": dict(id=rid, lease=key, **source)}
    key = data.get("lease")
    if not isinstance(key, str) or len(key) != 43 or not key.isascii():
        raise Problem(400, "Invalid lease")
    hit = db.execute(
        "SELECT id,replay FROM experiments WHERE session=? AND status='running' AND worker=? AND lease=?",
        (sid, worker, digest(key)),
    ).fetchone()
    if not hit:
        raise Problem(409, "Experiment no longer active")
    rid, parent = hit
    if action == "experiment-pulse":
        return {"active": True}
    if action != "experiment-finish":
        raise Problem(400, "Invalid experiment action")
    if set(data) == {"lease", "error"}:
        db.execute(
            "UPDATE experiments SET status='failed',lease=NULL,error=? WHERE id=?",
            (sessions._text(data["error"], "failure", 500), rid),
        )
    else:
        result = validate(data.get("result"))
        old = detail(db, sid, parent)["result"] if parent else None
        match = (
            None
            if not old
            else all(result[k] == old[k] for k in result if k != "duration_ms")
        )
        status = "completed" if result["exit_code"] == 0 else "failed"
        db.execute(
            "UPDATE experiments SET status=?,lease=NULL,result=?,matched=? WHERE id=?",
            (status, json.dumps(result), match, rid),
        )
    return {"ok": True}
