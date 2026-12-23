"""Voluntary lab directory for conversation handoffs, separate from runner access."""

from datetime import datetime, timezone
import json
import time

import handoffs
import sessions
from lab_access import Problem

LIFETIME = 7 * 86400
HARNESS = ("codex", "claude", "custom", "cpu", "gpu")


def _profile(data):
    if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
        raise Problem(400, "Choose whether to share availability")
    if data == {"enabled": False}:
        return None
    fields = {"enabled", "harnesses", "slots", "cpu_cores", "memory_mib", "skills"}
    if not data["enabled"] or data.keys() != fields:
        raise Problem(400, "Unexpected availability settings")
    for field, lower, upper in (
        ("slots", 1, 12), ("cpu_cores", 1, 256), ("memory_mib", 64, 1048576)
    ):
        if type(data[field]) is not int or not lower <= data[field] <= upper:
            raise Problem(400, f"{field} must be an integer from {lower} to {upper}")
    harnesses = data["harnesses"]
    if (
        type(harnesses) is not list
        or len(harnesses) > len(HARNESS)
        or any(h not in HARNESS for h in harnesses)
        or len(set(harnesses)) != len(harnesses)
    ):
        raise Problem(400, "Choose distinct supported capabilities")
    skills = data["skills"]
    if type(skills) is not list or len(skills) > 8:
        raise Problem(400, "List up to eight skills")
    clean = []
    for value in skills:
        if (
            not isinstance(value, str)
            or not value.isprintable()
            or not 1 <= len(value.strip()) <= 40
            or "," in value
        ):
            raise Problem(400, "Use skill names of 1–40 characters")
        clean.append(value.strip())
    if len({s.casefold() for s in clean}) != len(clean):
        raise Problem(400, "Remove duplicate skills")
    return dict(data, skills=clean)


def _loads(db, project):
    # Count named invitations and project-wide tasks actually picked up. Count
    # each handoff once through revisions, then release it upon acceptance.
    return dict(db.execute(
        """WITH assigned AS (
           SELECT id,recipient FROM research_handoffs
           WHERE project=? AND recipient IS NOT NULL AND owner<>recipient
           UNION
           SELECT h.id,b.owner FROM research_handoffs h
           JOIN research_branches b ON b.handoff=h.id
           WHERE h.project=? AND h.recipient IS NULL AND h.owner<>b.owner
        )
        SELECT recipient,count(*) FROM assigned a
        WHERE NOT EXISTS (
            SELECT 1 FROM research_contributions c
            JOIN research_decisions d ON d.contribution=c.id
            WHERE c.handoff=a.id AND c.owner=a.recipient AND d.status='accepted'
        ) GROUP BY recipient""",
        (project, project),
    ))


def dispatch(db, actor, route, data):
    sessions._member(actor)
    if route != "/api/capacity":
        raise Problem(404, "Unknown availability route")
    handoffs.schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS member_capacity (
        project TEXT NOT NULL, member INTEGER NOT NULL,
        profile TEXT NOT NULL, expires REAL NOT NULL,
        PRIMARY KEY(project, member))""")
    project, owner, now = actor["project"], actor["id"], time.time()
    db.execute("DELETE FROM member_capacity WHERE project=? AND expires<=?", (project, now))
    if data is not None:
        profile = _profile(data)
        if profile is None:
            db.execute("DELETE FROM member_capacity WHERE project=? AND member=?", (project, owner))
        else:
            db.execute(
                """INSERT INTO member_capacity VALUES(?,?,?,?)
                   ON CONFLICT(project,member) DO UPDATE SET
                   profile=excluded.profile,expires=excluded.expires""",
                (project, owner, json.dumps(profile), now + LIFETIME),
            )

    loads = _loads(db, project)
    members = {m["id"]: m["name"] for m in handoffs._members(db, actor)}
    mine = dict(id=owner, name=actor["name"], enabled=False, harnesses=[], skills=[],
                cpu_cores=1, memory_mib=1024, slots=1, load=loads.get(owner, 0),
                available=0, expires_at=None)
    contributors = []
    for member, body, expires in db.execute(
        "SELECT member,profile,expires FROM member_capacity WHERE project=? ORDER BY member",
        (project,),
    ):
        if member not in members:
            continue
        load = loads.get(member, 0)
        profile = json.loads(body)
        entry = dict(
            profile, id=member, name=members[member], load=load,
            available=max(0, profile["slots"] - load),
            expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat(),
        )
        if member == owner:
            mine = entry
        else:
            contributors.append(entry)
    return dict(mine=mine, contributors=contributors)
