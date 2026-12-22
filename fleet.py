"""Project-scoped registrations. The caller owns authorization and the write transaction."""

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone

from lab_access import Problem

TTL = 30
DEFAULT_CORES = 1
DEFAULT_MEMORY_MIB = 256
STAGES = ("plan", "execute", "verify")
HARNESSES = ("cpu", "codex", "claude", "custom")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fleet_workers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
        actor_id INTEGER NOT NULL, digest BLOB NOT NULL, name TEXT NOT NULL,
        model TEXT NOT NULL, harness TEXT NOT NULL, stages TEXT NOT NULL,
        last_seen REAL NOT NULL, literature INTEGER NOT NULL DEFAULT 0,
        cpu_cores INTEGER NOT NULL DEFAULT 1,
        memory_mib INTEGER NOT NULL DEFAULT 256)""")
    fields = {r[1] for r in db.execute("PRAGMA table_info(fleet_workers)")}
    for column, default in (
        ("literature", 0),
        ("parallel_capable", 0),
        ("cpu_cores", DEFAULT_CORES),
        ("memory_mib", DEFAULT_MEMORY_MIB),
    ):
        if column not in fields:
            db.execute(
                f"ALTER TABLE fleet_workers ADD COLUMN {column} INTEGER NOT NULL DEFAULT {default}"
            )
    db.execute("""CREATE INDEX IF NOT EXISTS fleet_presence
                  ON fleet_workers(project, last_seen DESC)""")


def capabilities(data):
    if not isinstance(data, dict) or set(data) - {
        "parallel_capable",
        "literature",
        "cpu_cores",
        "memory_mib",
    } != {
        "name",
        "model",
        "harness",
        "stages",
    }:
        raise Problem(400, "Expected name, model, harness and stages")
    if type(data.get("parallel_capable", False)) is not bool:
        raise Problem(400, "Parallel capability must be a boolean")
    if type(data.get("literature", False)) is not bool:
        raise Problem(400, "Literature permission must be a boolean")
    for key, default, low, high in (
        ("cpu_cores", DEFAULT_CORES, 1, 256),
        ("memory_mib", DEFAULT_MEMORY_MIB, 64, 1048576),
    ):
        value = data.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise Problem(400, f"{key} must be an integer from {low} to {high}")
    for key, limit in (("name", 80), ("model", 128)):
        text = data[key]
        if (
            not isinstance(text, str)
            or not text
            or text.strip() != text
            or not text.isprintable()
            or len(text) > limit
        ):
            raise Problem(400, f"Invalid worker {key}")
    harness, model = data["harness"], data["model"]
    if (
        harness not in HARNESSES
        or model == "any"
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model)
        or (harness == "cpu") != (model == "cpu")
    ):
        raise Problem(
            400, "Use model cpu for the CPU harness or a concrete external model"
        )
    stages = data["stages"]
    if (
        not isinstance(stages, list)
        or not 1 <= len(stages) <= len(STAGES)
        or any(s not in STAGES for s in stages)
        or len(set(stages)) != len(stages)
    ):
        raise Problem(
            400, "Choose one or more distinct stages from plan, execute, verify"
        )
    return data


def register(db, actor, data, now):
    capabilities(data)
    initialize(db)
    project = actor["project"]
    # Keep historical run metadata on objectives, not in an ever-growing session list.
    db.execute(
        "DELETE FROM fleet_workers WHERE project=? AND last_seen<?",
        (project, now - 7 * 86400),
    )
    secret = secrets.token_urlsafe(32)
    digest = hashlib.sha256(secret.encode()).digest()
    worker_id = db.execute(
        """INSERT INTO fleet_workers
        (project,actor_id,digest,name,model,harness,stages,literature,cpu_cores,memory_mib,parallel_capable,last_seen)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project,
            actor["id"],
            digest,
            data["name"],
            data["model"],
            data["harness"],
            json.dumps(data["stages"]),
            data.get("literature", False),
            data.get("cpu_cores", DEFAULT_CORES),
            data.get("memory_mib", DEFAULT_MEMORY_MIB),
            data.get("parallel_capable", False),
            now,
        ),
    ).lastrowid
    return {"id": worker_id, "secret": secret}


def _public(row, now):
    (
        worker_id,
        actor_id,
        name,
        model,
        harness,
        stages,
        literature,
        cpu_cores,
        memory_mib,
        parallel_capable,
        seen,
    ) = row
    return {
        "id": worker_id,
        "actor_id": actor_id,
        "name": name,
        "model": model,
        "harness": harness,
        "stages": json.loads(stages),
        "parallel_capable": bool(parallel_capable),
        "literature": bool(literature),
        "cpu_cores": cpu_cores,
        "memory_mib": memory_mib,
        "status": "online" if now - seen < TTL else "offline",
        "last_seen": datetime.fromtimestamp(seen, timezone.utc).isoformat(),
    }


def identify(db, actor, data, now):
    initialize(db)
    worker_id, secret = data.get("id"), data.get("secret")
    if (
        type(worker_id) is not int
        or not 0 < worker_id < 2**63
        or not isinstance(secret, str)
        or not secret.isascii()
        or len(secret) != 43
    ):
        raise Problem(403, "Invalid worker session")
    row = db.execute(
        """SELECT id, actor_id, name, model, harness, stages, literature, cpu_cores, memory_mib, parallel_capable, last_seen, digest
        FROM fleet_workers WHERE project=? AND actor_id=? AND id=?""",
        (actor["project"], actor["id"], worker_id),
    ).fetchone()
    if not row or not secrets.compare_digest(
        row[-1], hashlib.sha256(secret.encode()).digest()
    ):
        raise Problem(403, "Invalid worker session")
    db.execute("UPDATE fleet_workers SET last_seen=? WHERE id=?", (now, worker_id))
    return _public((*row[:-2], now), now)


def list_workers(db, actor, now):
    initialize(db)
    # Shared boards have a credentials table. Hide revoked and expired sessions immediately.
    valid = (
        ""
        if actor["project"] == "local"
        else """AND actor_id IN
        (SELECT id FROM credentials WHERE project=:project AND revoked IS NULL AND expires>:now)"""
    )
    rows = db.execute(
        f"""SELECT id,actor_id,name,model,harness,stages,literature,cpu_cores,memory_mib,parallel_capable,last_seen
        FROM fleet_workers WHERE project=:project {valid}
        ORDER BY last_seen DESC,id DESC""",
        {"project": actor["project"], "now": now},
    )
    public = [_public(row, now) for row in rows]
    if actor["project"] != "local":
        scopes = {
            k: json.loads(s)
            for k, s in db.execute(
                """SELECT c.id,a.scope FROM agent_keys a
            JOIN credentials c ON c.id=a.id WHERE c.project=? AND c.revoked IS NULL AND c.expires>?""",
                (actor["project"], now),
            )
        }
        for worker in public:
            oid = scopes.get(worker["actor_id"], {}).get("objective_id")
            if oid:
                worker["restricted_to"] = oid
    return public


def matches(worker, stage, model):
    return (
        worker["status"] == "online"
        and stage in worker["stages"]
        and model == worker["model"]
    )
