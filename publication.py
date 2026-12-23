"""Owner-only snapshots selected for the cloud dashboard.

The caller holds the authorized board write transaction. A withdrawn UUID keeps
only its owner and project binding so an offline publisher cannot revive it.
"""

from datetime import datetime, timezone
from uuid import UUID

import sessions
from lab_access import Problem


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS publications (
        project TEXT NOT NULL, owner INTEGER NOT NULL, id TEXT NOT NULL,
        title TEXT, text TEXT, created_at TEXT,
        PRIMARY KEY(project,owner,id),
        CHECK ((title IS NULL AND text IS NULL AND created_at IS NULL) OR
               (title IS NOT NULL AND text IS NOT NULL AND created_at IS NOT NULL))
    )""")


def records(db, actor):
    sessions._member(actor)
    _schema(db)
    return [
        dict(id=ident, title=title, text=text, created_at=created)
        for ident, title, text, created in db.execute(
            """SELECT id,title,text,created_at FROM publications
               WHERE project=? AND owner=? AND created_at IS NOT NULL
               ORDER BY created_at DESC, id""",
            (actor["project"], actor["id"]),
        )
    ]


def _identifier(value):
    if isinstance(value, str) and len(value) == 36:
        try:
            canonical = str(UUID(value))
        except ValueError:
            pass
        else:
            if canonical == value.lower():
                return canonical
    raise Problem(400, "Use a hyphenated publication UUID")


def dispatch(db, actor, route, data):
    sessions._member(actor)
    if not actor["id"]:
        raise Problem(403, "Use a personal lab credential")
    project, owner = actor["project"], actor["id"]
    if route == "/api/publications/identity" and data is None:
        return dict(member=owner, name=actor["name"], project=project)
    if route == "/api/publications" and data is None:
        return records(db, actor)
    remove = route == "/api/publications/remove"
    if data is None or (not remove and route != "/api/publications"):
        raise Problem(404, "Unknown publication route")
    fields = {"id"} if remove else {"id", "title", "text"}
    if not isinstance(data, dict) or set(data) != fields:
        raise Problem(400, "Expected only " + ", ".join(sorted(fields)))
    ident = _identifier(data["id"])
    key = (project, owner, ident)
    _schema(db)
    if remove:
        # An upload may still be in transit. Withdrawal wins in either order.
        db.execute(
            """INSERT INTO publications(project,owner,id) VALUES(?,?,?)
               ON CONFLICT(project,owner,id) DO UPDATE
               SET title=NULL,text=NULL,created_at=NULL""",
            key,
        )
        return dict(id=ident, removed=True)

    title = sessions._text(data["title"], "title", 180)
    text = sessions._text(data["text"], "report")
    prior = db.execute(
        "SELECT title,text,created_at FROM publications WHERE project=? AND owner=? AND id=?",
        key,
    ).fetchone()
    if prior is None:
        created = datetime.now(timezone.utc).isoformat()
        db.execute(
            """INSERT INTO publications(project,owner,id,title,text,created_at)
               VALUES(?,?,?,?,?,?)""",
            (*key, title, text, created),
        )
    else:
        if prior[2] is None:
            raise Problem(409, "Report withdrawn. Choose a new publication ID to publish again.")
        if prior[:2] != (title, text):
            raise Problem(409, "This publication ID already identifies a different report.")
        created = prior[2]
    return dict(id=ident, title=title, text=text, created_at=created)
