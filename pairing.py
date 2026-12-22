"""Project-scoped, short-lived access to the stage queue."""

from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
import time
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import fleet
from lab_access import Problem, digest


@lru_cache(maxsize=1)
def runner():
    """Build a deterministic zipapp from a fixed list of public client modules."""
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name in (
            "node",
            "session_runner",
            "companion",
            "sandbox_run",
            "worker",
            "reasoning",
            "fleet",
            "lab_access",
            "library_review",
            "__main__",
        ):
            source = (
                b"from node import main\nmain()\n"
                if name == "__main__"
                else Path(__file__).with_name(name + ".py").read_bytes()
            )
            archive.writestr(ZipInfo(name + ".py"), source, compress_type=ZIP_DEFLATED)
    return data.getvalue()


def enforce(actor, route, data):
    scope = actor.get("scope")
    if not scope:
        return
    if route == "/api/session" and data is None:
        return
    if "session_id" in scope:
        if data is not None and route in {
            f"/api/sessions/{scope['session_id']}/{action}"
            for action in (
                "poll",
                "pulse",
                "finish",
                "fail",
                "experiment-pulse",
                "experiment-poll",
                "experiment-finish",
            )
        }:
            return
        raise Problem(403, "This key only serves its private session")
    if route == "/api/workers/policy":
        return  # Only this stage credential can modify its own contribution policy.
    if data is None or route not in {
        "/api/workers/" + action
        for action in ("register", "poll", "heartbeat", "submit", "fail")
    }:
        raise Problem(403, "Agent keys can only work assigned stages")
    if route.endswith("/register"):
        fleet.capabilities(data)
        if (
            data["harness"] != scope["harness"]
            or data["model"] != scope["model"]
            or not set(data["stages"]) <= set(scope["stages"])
            or data.get("literature")
        ):
            raise Problem(403, "Registration exceeds the agent key's permissions")


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def dispatch(db, actor, route, data, shared):
    if not shared or actor["role"] != "lead":
        raise Problem(403, "Only shared project leads can manage agent keys")
    now = time.time()
    project = actor["project"]
    if route == "/api/agent-keys":
        rows = db.execute(
            """SELECT c.id,c.name,c.expires,a.scope FROM agent_keys a
         JOIN credentials c ON c.id=a.id WHERE json_extract(a.scope,'$.session_id') IS NULL AND c.project=? AND c.revoked IS NULL AND c.expires>?
         ORDER BY c.id DESC""",
            (project, now),
        ).fetchall()
        if data is None:
            return [
                dict(id=i, name=n, expires_at=stamp(e), **json.loads(s))
                for i, n, e, s in rows
            ]
        data = dict(data)
        target = {}
        if "objective_id" in data:
            import objectives

            objectives.schema(db)
            oid = objectives.number(data, "objective_id", 1, 2**63 - 1)
            row = objectives.load(db, project, oid)
            if row["status"] not in objectives.STAGES or row.get("literature_query"):
                raise Problem(
                    409, "Choose an open objective without a literature search"
                )
            target["objective_id"] = data.pop("objective_id")
        if set(data) != {"name", "harness", "model", "stages"}:
            raise Problem(400, "Specify a name, harness, model and stages")
        fleet.capabilities(data)
        if target:
            for stage in data["stages"]:
                model = (
                    row.get("verifier_model", row["model"])
                    if stage == "verify"
                    else row["model"]
                )
                if data["model"] != model:
                    raise Problem(
                        400, "Use the model required for this objective and role"
                    )
        if len(rows) >= 32:
            raise Problem(409, "Revoke an unused key before adding more agents")
        expires = min(
            now + 7200,
            db.execute(
                "SELECT expires FROM credentials WHERE id=?", (actor["id"],)
            ).fetchone()[0],
        )
        token = "ros_agent_" + secrets.token_urlsafe(32)
        key = db.execute(
            """INSERT INTO credentials(project,name,role,digest,issued,expires)
          VALUES(?,?,'worker',?,?,?)""",
            (project, data["name"], digest(token), now, expires),
        ).lastrowid
        scope = {k: data[k] for k in ("harness", "model", "stages")}
        scope.update(target)
        db.execute(
            "INSERT INTO agent_keys VALUES(?,?,?)",
            (key, actor["id"], json.dumps(scope)),
        )
        return dict(id=key, token=token, expires_at=stamp(expires))
    m = re.fullmatch(r"/api/agent-keys/([0-9]{1,18})/revoke", route)
    if m and data == {}:
        key = int(m[1])
        changed = db.execute(
            """UPDATE credentials SET revoked=? WHERE project=? AND id=? AND revoked IS NULL
         AND id IN (SELECT id FROM agent_keys WHERE json_extract(scope,'$.session_id') IS NULL)""",
            (now, project, key),
        )
        if not changed.rowcount:
            raise Problem(404, "Unknown or revoked agent key")
        import objectives

        objectives.schema(db)
        objectives.reap(db, project, now, shared)
        return dict(id=key, revoked=True)
    raise Problem(404, "Unknown agent key action")


def session_key(db, actor, route, data, shared):
    """Rotate or disable the only runner credential for this private session."""
    import sessions

    m = re.fullmatch(r"/api/sessions/([0-9]{1,18})/(key|disconnect)", route)
    if (
        not m
        or not shared
        or actor["role"] not in ("lead", "researcher")
        or not isinstance(data, dict)
    ):
        raise Problem(403, "A shared session owner is required")
    key_request = m[2] == "key"
    if data:
        if key_request:
            if not (
                (set(data) == {"persistent"} and type(data["persistent"]) is bool)
                or (set(data) == {"if_idle"} and data["if_idle"] is True)
            ):
                raise Problem(403, "Invalid session key options")
        elif (
            set(data) != {"key_id"}
            or type(data["key_id"]) is not int
            or not 0 < data["key_id"] < 2**63
        ):
            raise Problem(403, "Invalid session key ID")
    sessions.schema(db)
    sid = int(m[1])
    row = sessions.owned(db, actor, sid)
    if data.get("if_idle"):
        # An automatic desktop attach must not evict another contributor's runner.
        online = db.execute(
            """SELECT 1 FROM session_presence p JOIN credentials c ON c.id=p.worker
            WHERE p.session=? AND p.seen>? AND c.revoked IS NULL AND c.expires>?""",
            (sid, time.time() - sessions.LEASE_SECONDS, time.time()),
        ).fetchone()
        if online or row["status"] == "running":
            raise Problem(
                409, "An agent is already connected. Manage it from the session."
            )
    if "key_id" in data:
        # Roll back a cancelled native launch without revoking any replacement.
        changed = db.execute(
            """UPDATE credentials SET revoked=? WHERE revoked IS NULL AND id=?
           AND id IN (SELECT id FROM agent_keys WHERE issuer=? AND json_extract(scope,'$.session_id')=?)""",
            (time.time(), data["key_id"], actor["id"], sid),
        )
        return {"revoked": bool(changed.rowcount)}
    if m[2] == "disconnect" and sessions.loops.active(row):
        sessions.loops.owner(db, actor, sid, "loop-stop", {})
    now = time.time()
    db.execute(
        """UPDATE credentials SET revoked=? WHERE revoked IS NULL AND id IN
       (SELECT id FROM agent_keys WHERE issuer=? AND json_extract(scope,'$.session_id')=?)""",
        (now, actor["id"], sid),
    )
    if m[2] == "disconnect":
        return {"revoked": True}
    expires = min(
        now + (30 * 86400 if data.get("persistent") else 7200),
        db.execute(
            "SELECT expires FROM credentials WHERE id=?", (actor["id"],)
        ).fetchone()[0],
    )
    scope = dict(
        session_id=sid, issuer=actor["id"], harness=row["harness"], model=row["model"]
    )
    token = "ros_agent_" + secrets.token_urlsafe(32)
    key = db.execute(
        """INSERT INTO credentials(project,name,role,digest,issued,expires)
        VALUES(?,?,'worker',?,?,?)""",
        (actor["project"], "Session " + str(sid), digest(token), now, expires),
    ).lastrowid
    db.execute(
        "INSERT INTO agent_keys VALUES(?,?,?)", (key, actor["id"], json.dumps(scope))
    )
    return dict(id=key, token=token, expires_at=stamp(expires))
