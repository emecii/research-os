"""Read model for the results website. Never serialize workspace objects here."""
import json
from datetime import datetime, timezone

import handoffs
import publication
import sessions
from lab_access import Problem


def _study(ident, title, updated):
    return dict(id=ident, title=title, updated_at=updated, total=0, accepted=0,
                review=0, active=0, findings=[], reports=[])


def overview(db, actor):
    sessions._member(actor)
    handoffs.schema(db)
    project, owner = actor["project"], actor["id"]
    studies = {}
    for sid, updated, raw in db.execute(
        """SELECT id, updated, body FROM research_sessions WHERE project=? AND owner=?
           AND (json_array_length(body,'$.syntheses')>0
                OR json_array_length(body,'$.dashboard_messages')>0
                OR id IN (SELECT json_extract(c.body,'$.session_id')
                    FROM research_checkpoints c JOIN research_handoffs h ON h.checkpoint=c.id
                    WHERE c.project=? AND c.owner=? AND h.owner=c.owner AND h.project=c.project))""",
        (project, owner, project, owner),
    ):
        row = json.loads(raw)
        study = _study(sid, row["title"], datetime.fromtimestamp(updated, timezone.utc).isoformat())
        selected = set(row.get("dashboard_messages", []))
        batches = {b.get("reply_id"): b for b in row.get("syntheses", []) if b.get("reply_id")}
        for message in reversed(row["messages"]):
            mid = message["id"]
            if message["role"] != "assistant" or message.get("imported_from"):
                continue
            batch = batches.get(mid)
            if batch and batch["id"] == message.get("report_for"):
                sources = [dict(task_id=i, contribution_id=batch["accepted"][str(i)])
                           for i in batch["tasks"]]
                title = f"Final synthesis · Plan #{batch['id']}"
            elif mid in selected and not message.get("report_for"):
                sources, title = [], f"Saved result · {row['title']}"
            else:
                continue
            study["reports"].append(dict(id=f"{sid}-{mid}", title=title, text=message["text"],
                                         created_at=message["at"], sources=sources))
        studies[sid] = study

    # Only the handoff owner receives private accepted summaries. Other members
    # of the same lab cannot read them through the results site.
    states = {}
    for hid, sid, title, cid, status, at, body, started in db.execute(
        """SELECT h.id,json_extract(c.body,'$.session_id'),json_extract(c.body,'$.title'),
                  a.id,d.status,d.reviewed_at,
                  CASE WHEN d.status='accepted' THEN a.body END,
                  EXISTS(SELECT 1 FROM research_branches b WHERE b.handoff=h.id)
           FROM research_handoffs h JOIN research_checkpoints c
                ON c.id=h.checkpoint AND c.project=h.project AND c.owner=h.owner
           LEFT JOIN research_contributions a ON a.handoff=h.id
           LEFT JOIN research_decisions d ON d.contribution=a.id AND d.reviewed_by=h.owner
           WHERE h.project=? AND h.owner=? ORDER BY h.id DESC,a.id DESC""", (project, owner)
    ):
        study = studies.get(sid)
        if not study:
            continue
        if hid not in states:
            study["total"] += 1
            states[hid] = (study, 1 if started else 0)
        rank = states[hid][1]
        if status == "accepted":
            source = handoffs._read(cid, body)
            study["findings"].append(dict(id=cid, title=title, summary=source["summary"],
                                           author=source["author"], accepted_at=at, task_id=hid))
            rank = 3
        elif cid and status is None:
            rank = max(rank, 2)
        states[hid] = (study, rank)
    for study, rank in states.values():
        if rank:
            study[("active", "review", "accepted")[rank-1]] += 1

    # Standalone desktop publications have no cloud session or review history.
    for report in publication.records(db, actor):
        key = "publication-" + report["id"]
        study = _study(key, report["title"], report["created_at"])
        study["reports"].append(dict(report, id=key, sources=[]))
        studies[key] = study

    # Board tasks have always been project-visible. Exclude drafts, review
    # comments, experiment traces, credentials, attachments and runner details.
    for tid, raw in db.execute("SELECT id,payload FROM tasks WHERE project=?", (project,)):
        task = json.loads(raw)
        status = task["status"]
        if status == "cancelled":
            continue
        at = task["events"][-1]["at"]
        study = _study(f"board-{tid}", task["title"], at)
        study["total"] = 1
        if status == "accepted":
            study["accepted"] = 1
            submissions = task.get("submissions", [])
            study["findings"].append(dict(id=f"board-{tid}", task_id=tid,
                title=task["title"], summary=task["findings"], accepted_at=at,
                author=submissions[-1]["actor"] if submissions else "Lab member"))
        elif status in ("running", "review"):
            study["active" if status == "running" else "review"] = 1
        studies[study["id"]] = study
    visible = [s for s in studies.values() if s["total"] or s["reports"]]
    return dict(project=project, name=actor["name"],
                studies=sorted(visible, key=lambda s: s["updated_at"], reverse=True))


def select(db, row, data):
    if (set(data) != {"message_id", "visible"} or type(data["message_id"]) is not int
            or type(data["visible"]) is not bool):
        raise Problem(400, "Choose a completed reply and visibility")
    mid = data["message_id"]
    if not any(m["id"] == mid and m["role"] == "assistant" and not m.get("report_for")
               and not m.get("imported_from") for m in row["messages"]):
        raise Problem(400, "Choose a completed reply from this session")
    choices = set(row.get("dashboard_messages", []))
    (choices.add if data["visible"] else choices.discard)(mid)
    row["dashboard_messages"] = sorted(choices)
    sessions.save(db, row)
    return {"dashboard_messages": row["dashboard_messages"]}


def _access_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_sessions(
        digest BLOB PRIMARY KEY, member INTEGER NOT NULL, original BLOB NOT NULL,
        expires REAL NOT NULL)""")


def signin(db, actor):
    import secrets
    import time
    from lab_access import digest
    sessions._member(actor)
    _access_table(db)
    now = time.time()
    db.execute("DELETE FROM dashboard_sessions WHERE expires<=?", (now,))
    source = db.execute("SELECT digest,expires FROM credentials WHERE id=?", (actor["id"],)).fetchone()
    if not source:
        raise Problem(403, "Use a personal lab token")
    token = "ros_view_" + secrets.token_urlsafe(32)
    expires = min(now + 8 * 3600, source[1])
    db.execute("INSERT INTO dashboard_sessions VALUES(?,?,?,?)",
               (digest(token), actor["id"], source[0], expires))
    return dict(token=token, expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat())


def member(db, token, now):
    from lab_access import digest
    _access_table(db)
    return db.execute("""SELECT c.id,c.project,c.name,c.role FROM credentials c
        JOIN dashboard_sessions s ON s.member=c.id AND s.original=c.digest
        WHERE s.digest=? AND s.expires>? AND c.expires>? AND c.revoked IS NULL
        AND c.role IN ('lead','researcher')
        AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=c.id)""",
        (digest(token), now, now)).fetchone()


def logout(db, authorization):
    from lab_access import digest
    token = (authorization or "").partition(" ")[2]
    if not token.startswith("ros_view_"):
        raise Problem(403, "Use a dashboard session")
    db.execute("DELETE FROM dashboard_sessions WHERE digest=?", (digest(token),))
    return {"ok": True}
