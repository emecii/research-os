"""Append-only, task-scoped evidence and a reproducible CPU example."""

import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time

from lab_access import Problem, authorized

MAX_FILE = 350 * 1024
MAX_FILES = 50


def example(db, actor):
    from server import create, transition
    from worker import demo, parse_spec

    if actor["role"] != "lead":
        raise Problem(403, "Only leads may launch the sample")
    spec = parse_spec(
        (Path(__file__).parent / "examples/research.md").read_text(encoding="utf8")
    )
    task = create(db, spec, time.time(), actor)
    task_id = task["id"]
    run = transition(
        db,
        task_id,
        "claim",
        {"worker": "Built-in CPU", "model": "demo"},
        time.time(),
        actor,
    )
    return transition(
        db, task_id, "submit", {"lease": run["lease"], **demo(run)}, time.time(), actor
    )


def store(db, actor, task, data):
    if actor["role"] not in ("lead", "researcher"):
        raise Problem(403, "Only leads and researchers can attach files")
    if task["status"] in ("accepted", "cancelled"):
        raise Problem(409, "This task is closed")
    name = data.get("name")
    if (
        set(data) != {"name", "content"}
        or not isinstance(name, str)
        or not name.strip(" .")
        or not name.isprintable()
        or len(name) > 180
        or any(char in name for char in "/\\:")
        or not isinstance(data["content"], str)
    ):
        raise Problem(400, "Expected a file name and Base64 content")
    try:
        blob = base64.b64decode(data["content"], validate=True)
    except ValueError:
        raise Problem(400, "Invalid Base64 file") from None
    if not blob or len(blob) > MAX_FILE:
        raise Problem(413, "Attach a nonempty file up to 350 KiB")
    task_id = task["id"]
    sha = hashlib.sha256(blob).hexdigest()
    previous = db.execute(
        "SELECT id,sha256,name FROM evidence WHERE task=?", (task_id,)
    ).fetchall()
    for item_id, digest, label in previous:
        if digest == sha and name == label:
            return item_id
    if len(previous) >= MAX_FILES:
        raise Problem(409, "Task already contains 50 attachments")
    now = datetime.now(timezone.utc).isoformat()
    item_id = db.execute(
        """INSERT INTO evidence(task,name,size,sha256,author,at,content)
                           VALUES(?,?,?,?,?,?,?)""",
        (task_id, name, len(blob), sha, actor["name"], now, blob),
    ).lastrowid
    task["events"].append(
        dict(
            kind="attachment",
            actor=actor["name"],
            actor_id=actor["id"],
            at=now,
            message=f"Attached {name} · {sha[:12]}",
            file_id=item_id,
        )
    )
    # Updating a task payload must preserve its live lease.
    db.execute("UPDATE tasks SET payload=? WHERE id=?", (json.dumps(task), task_id))
    return item_id


def dispatch(path, route, data, authorization, shared):
    with authorized(path, authorization, shared=shared) as (db, actor):
        if route == "/api/demo" and data == {}:
            return example(db, actor)
        match = re.fullmatch(
            r"/api/tasks/([0-9]{1,18})/files(?:/([0-9]{1,18}))?", route
        )
        if not match or (match[2] and data is not None):
            raise Problem(404, "Unknown evidence route")
        task_id = int(match[1])
        row = db.execute(
            "SELECT payload FROM tasks WHERE id=? AND project=?",
            (task_id, actor["project"]),
        ).fetchone()
        if not row:
            raise Problem(404, "Unknown task")
        db.execute("""CREATE TABLE IF NOT EXISTS evidence (
                   id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks(id),
                   name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
                   author TEXT NOT NULL, at TEXT NOT NULL, content BLOB NOT NULL,
                   UNIQUE(task,sha256,name))""")
        item_id = int(match[2]) if match[2] else None
        if data is not None:
            item_id = store(db, actor, json.loads(row[0]), data)
        fields = "id,name,size,sha256,author,at"
        sql = f"SELECT {fields} FROM evidence WHERE task=? ORDER BY id DESC"
        if item_id is None:
            return [
                dict(zip(fields.split(","), row)) for row in db.execute(sql, (task_id,))
            ]
        result = db.execute(
            f"SELECT {fields},content FROM evidence WHERE task=? AND id=?",
            (task_id, item_id),
        ).fetchone()
        if not result:
            raise Problem(404, "Unknown attachment")
        metadata = dict(zip(fields.split(","), result))
        if data is None:
            metadata["content"] = base64.b64encode(result[-1]).decode("ascii")
        return metadata
