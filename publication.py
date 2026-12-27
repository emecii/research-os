"""Private dashboard snapshots and explicitly authorized guest review links.

The caller holds the authorized board write transaction. A withdrawn UUID keeps
only its owner and project binding so an offline publisher cannot revive it.
"""

import re
import secrets
import time
from datetime import datetime, timezone
from uuid import UUID

import sessions
from lab_access import Problem, check_mode, digest, transaction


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
    if route in ("/api/publications/reviews", "/api/publications/review-create",
                 "/api/publications/review-revoke"):
        return _manage_reviews(db, actor, route, data)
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
        _review_schema(db)
        for table in ("review_links", "review_comments"):
            db.execute(f"DELETE FROM {table} WHERE project=? AND owner=? AND publication=?", key)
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


def _review_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS review_links (
        project TEXT NOT NULL, owner INTEGER NOT NULL, publication TEXT NOT NULL,
        generation INTEGER NOT NULL, secret_hash BLOB UNIQUE, member_hash BLOB NOT NULL,
        expires REAL NOT NULL, PRIMARY KEY(project,owner,publication)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS review_comments (
        id INTEGER PRIMARY KEY, project TEXT NOT NULL, owner INTEGER NOT NULL,
        publication TEXT NOT NULL, generation INTEGER NOT NULL,
        text TEXT NOT NULL, at TEXT NOT NULL
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS review_thread ON
        review_comments(project,owner,publication,generation,id)""")


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _manage_reviews(db, actor, route, data):
    _schema(db)
    _review_schema(db)
    owner = actor["project"], actor["id"]
    now = time.time()
    if route == "/api/publications/reviews" and data is None:
        reviews = {}
        for ident, title, expires, active in db.execute("""
            SELECT p.id, p.title, l.expires,
                   l.secret_hash IS NOT NULL AND l.expires>? AND c.digest=l.member_hash
            FROM review_links l
            JOIN publications p ON p.project=l.project AND p.owner=l.owner AND p.id=l.publication
            JOIN credentials c ON c.id=l.owner AND c.project=l.project
            WHERE l.project=? AND l.owner=? AND p.created_at IS NOT NULL
            ORDER BY p.created_at DESC, p.id""", (now, *owner)):
            reviews[ident] = dict(id=ident, title=title, expires_at=_iso(expires),
                                  active=bool(active), comments=[])
        for ident, text, at in db.execute("""
            SELECT publication,text,at FROM review_comments
            WHERE project=? AND owner=? ORDER BY id""", owner):
            if ident in reviews:
                reviews[ident]["comments"].append(dict(text=text, at=at))
        return dict(reviews=list(reviews.values()))
    if data is None or route == "/api/publications/reviews":
        raise Problem(404, "Unknown review action")
    if not isinstance(data, dict) or set(data) != {"id"}:
        raise Problem(400, "Choose one publication ID")
    ident = _identifier(data["id"])
    key = (*owner, ident)
    if route == "/api/publications/review-revoke":
        db.execute("""UPDATE review_links SET secret_hash=NULL
                      WHERE project=? AND owner=? AND publication=?""", key)
        return dict(id=ident, revoked=True)
    row = db.execute("""
        SELECT c.digest,c.expires FROM publications p JOIN credentials c
          ON c.id=p.owner AND c.project=p.project
        WHERE p.project=? AND p.owner=? AND p.id=? AND p.created_at IS NOT NULL
    """, key).fetchone()
    if not row:
        raise Problem(404, "Choose a current publication from your dashboard")
    token = "ros_review_" + secrets.token_urlsafe(32)
    expires = min(row[1], now + 7 * 86400)
    # A new guest never sees comments made under an earlier link.
    db.execute("""
        INSERT INTO review_links(project,owner,publication,generation,secret_hash,member_hash,expires)
        VALUES (?,?,?,1,?,?,?)
        ON CONFLICT(project,owner,publication) DO UPDATE SET
            generation=generation+1, secret_hash=excluded.secret_hash,
            member_hash=excluded.member_hash, expires=excluded.expires
    """, (*key, digest(token), row[0], expires))
    return dict(token=token, expires_at=_iso(expires))


def guest(path, data, authorization, shared):
    """Authorize one snapshot, without granting the holder lab membership."""
    method, _, token = (authorization or "").partition(" ")
    denial = "Review link unavailable. Ask the researcher for a current link."
    if not shared or method.lower() != "bearer" or not re.fullmatch(r"ros_review_[A-Za-z0-9_-]{43}", token):
        raise Problem(401, denial)
    with transaction(path) as db:
        check_mode(db, True)
        _schema(db)
        _review_schema(db)
        now = time.time()
        row = db.execute("""
            SELECT l.project,l.owner,l.publication,l.generation,
                   p.title,p.text,p.created_at,l.expires
            FROM review_links l
            JOIN credentials c ON c.id=l.owner AND c.project=l.project AND c.digest=l.member_hash
            JOIN publications p ON p.project=l.project AND p.owner=l.owner AND p.id=l.publication
            WHERE l.secret_hash=? AND l.expires>? AND p.created_at IS NOT NULL
              AND c.revoked IS NULL AND c.expires>? AND c.role IN ('lead','researcher')
              AND NOT EXISTS (SELECT 1 FROM agent_keys a WHERE a.id=l.owner)
        """, (digest(token), now, now)).fetchone()
        if not row:
            raise Problem(401, denial)
        key = row[:4]
        comments = [dict(text=text, at=at) for text, at in db.execute("""
            SELECT text,at FROM review_comments
            WHERE project=? AND owner=? AND publication=? AND generation=? ORDER BY id
        """, key)]
        if data is not None:
            if not isinstance(data, dict) or set(data) != {"text"}:
                raise Problem(400, "Send only the comment text")
            text = sessions._text(data["text"], "comment", 2000).strip()
            if token in text:
                raise Problem(400, "Remove the private review link from your comment")
            if len(comments) >= 50:
                raise Problem(429, "Comment limit reached. Ask for a new review link.")
            at = _iso(now)
            db.execute("""
                INSERT INTO review_comments(project,owner,publication,generation,text,at)
                VALUES (?,?,?,?,?,?)
            """, (*key, text, at))
            comments.append(dict(text=text, at=at))
        return dict(title=row[4], text=row[5], created_at=row[6], expires_at=_iso(row[7]),
                    comments=comments)
