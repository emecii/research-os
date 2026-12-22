"""Contributor preferences and objective dispatch counts, scoped to a credential.

Call inside the coordinator's authorized write transaction. The active lease belongs
to the worker session, but reconnecting does not reset the contributor's allowance.
"""

import json
from collections import Counter

from lab_access import Problem


def prepare(db, project, day):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='contribution_policy'"
    ).fetchone():
        db.execute("""CREATE TABLE contribution_policy (
            project TEXT NOT NULL, actor INTEGER NOT NULL,
            paused INTEGER NOT NULL DEFAULT 0, daily_limit INTEGER,
            day TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(project, actor))""")
        # A mid-day upgrade must count today's starts, including failed attempts.
        counts = Counter()
        for lab, body in db.execute("SELECT project, body FROM objectives"):
            for attempt in json.loads(body).get("attempts", []):
                if attempt["started_at"][:10] == day:
                    counts[lab, attempt["actor_id"]] += 1
        db.executemany(
            "INSERT INTO contribution_policy(project, actor, day, used) VALUES(?,?,?,?)",
            ((lab, actor, day, n) for (lab, actor), n in counts.items()),
        )
    db.execute(
        "UPDATE contribution_policy SET used=0, day=? WHERE project=? AND day<?",
        (day, project, day),
    )


def policy(db, actor, day, data=None):
    project, owner = actor["project"], actor["id"]
    prepare(db, project, day)
    if data is not None:
        if not isinstance(data, dict) or set(data) - {"expected"} != {"paused", "daily_limit"}:
            raise Problem(400, "Expected paused and daily_limit")
        if "expected" in data:
            # Do not let an old browser tab or CLI accidentally undo a pause.
            current = db.execute(
                "SELECT paused, daily_limit FROM contribution_policy WHERE project=? AND actor=?",
                (project, owner),
            ).fetchone()
            previous, cap = current or (False, None)
            if data["expected"] != {"paused": bool(previous), "daily_limit": cap}:
                raise Problem(409, "Contribution settings changed. Reload and try again.")
        limit = data["daily_limit"]
        if type(data["paused"]) is not bool:
            raise Problem(400, "paused must be a boolean")
        if limit is not None and (type(limit) is not int or not 1 <= limit <= 10000):
            raise Problem(400, "daily_limit must be an integer from 1 to 10000 or null")
        db.execute(
            """INSERT INTO contribution_policy(project, actor, day, paused, daily_limit)
               VALUES(?,?,?,?,?) ON CONFLICT(project, actor) DO UPDATE SET
               paused=excluded.paused, daily_limit=excluded.daily_limit""",
            (project, owner, day, data["paused"], limit),
        )
    row = db.execute(
        "SELECT paused, daily_limit, used, day FROM contribution_policy WHERE project=? AND actor=?",
        (project, owner),
    ).fetchone()
    paused, limit, used, day = row or (False, None, 0, day)
    return {"paused": bool(paused), "daily_limit": limit, "used": used, "day": day}


def record_start(db, actor, day):
    """Reserve a start alongside the project debit and lease in the same transaction."""
    db.execute(
        """INSERT INTO contribution_policy(project, actor, day, used) VALUES(?,?,?,1)
           ON CONFLICT(project, actor) DO UPDATE SET used=used+1""",
        (actor["project"], actor["id"], day),
    )


def annotate(db, project, workers):
    rows = db.execute(
        "SELECT actor, paused, daily_limit, used FROM contribution_policy WHERE project=?",
        (project,),
    )
    policies = {
        owner: (bool(paused), limit, used) for owner, paused, limit, used in rows
    }
    for worker in workers:
        paused, limit, used = policies.get(worker["actor_id"], (False, None, 0))
        worker.update(paused=paused, daily_limit=limit, daily_used=used)


def available(paused, limit, used):
    return not paused and (limit is None or used < limit)
