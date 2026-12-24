"""Research OS project credentials. Run on the host that owns the SQLite database."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


ROLES = ("lead", "researcher", "worker")
LOCAL = {"project": "local", "name": "Local user", "role": "lead", "id": 0}


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def check_mode(db, shared):
    if db.execute("SELECT shared FROM board_mode").fetchall() != [(int(shared),)]:
        raise Problem(403, "Database access mode mismatch. Use a separate database.")


def initialize(path, shared=True):
    """Stamp mode once. Pre-upgrade boards are always local, including empty ones."""
    with transaction(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS board_mode (shared INTEGER NOT NULL)")
        if not db.execute("SELECT 1 FROM board_mode").fetchone():
            legacy = db.execute("SELECT 1 FROM sqlite_master WHERE name='tasks'").fetchone()
            db.execute("INSERT INTO board_mode VALUES (?)", (int(shared and not legacy),))
        check_mode(db, shared)
        db.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY, payload TEXT NOT NULL, digest BLOB, expiry REAL
        )""")
        cols = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
        if "project" not in cols:
            db.execute("ALTER TABLE tasks ADD COLUMN project TEXT NOT NULL DEFAULT 'local'")
        if "owner" not in cols:
            db.execute("ALTER TABLE tasks ADD COLUMN owner INTEGER")
            db.execute("UPDATE tasks SET owner=0 WHERE digest IS NOT NULL")
        db.execute("CREATE INDEX IF NOT EXISTS queue ON tasks(project, id)")
        if shared:
            db.execute("""CREATE TABLE IF NOT EXISTS credentials (
                id INTEGER PRIMARY KEY, project TEXT NOT NULL, name TEXT NOT NULL,
                role TEXT NOT NULL, digest BLOB UNIQUE NOT NULL, issued REAL NOT NULL,
                expires REAL NOT NULL, revoked REAL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS agent_keys (
                id INTEGER PRIMARY KEY, issuer INTEGER NOT NULL, scope TEXT NOT NULL
            )""")


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def issue(path, project, name, role, days=30):
    if (not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project) or project == "local"
            or role not in ROLES or not 1 <= days <= 365 or not name.strip()
            or len(name) > 100 or not name.isprintable()):
        raise ValueError("Use a lowercase project slug other than local, a printable name, "
                         "a valid role and a lifetime of 1–365 days.")
    initialize(path, shared=True)
    token = "ros_" + secrets.token_urlsafe(32)
    now = time.time()
    with transaction(path) as db:
        check_mode(db, True)
        db.execute("""INSERT INTO credentials(project,name,role,digest,issued,expires)
                      VALUES (?,?,?,?,?,?)""",
                   (project, name.strip(), role, digest(token), now, now + days * 86400))
    return token


def release_owned(db, owner, now, reason):
    rows = db.execute("SELECT id,payload FROM tasks WHERE owner=?", (owner,)).fetchall()
    for task_id, payload in rows:
        task = json.loads(payload)
        task.update(status="open", worker="", run_model="")
        task["events"].append({"message": reason, "actor": "System", "kind": "release",
                               "at": datetime.fromtimestamp(now, timezone.utc).isoformat()})
        db.execute("UPDATE tasks SET owner=NULL,digest=NULL,expiry=NULL,payload=? WHERE id=?",
                   (json.dumps(task), task_id))


def rotate_member(path, token_id, days=30):
    """Keep the same member and workspace ownership while replacing their secret."""
    if not 1 <= days <= 365:
        raise ValueError("Choose a lifetime of 1 to 365 days")
    token = "ros_" + secrets.token_urlsafe(32)
    with transaction(path) as db:
        check_mode(db, True)
        now = time.time()
        updated = db.execute("""UPDATE credentials SET digest=?,issued=?,expires=?
            WHERE id=? AND role IN ('lead','researcher') AND revoked IS NULL""",
            (digest(token), now, now + 86400*days, token_id))
        if not updated.rowcount:
            raise ValueError("Choose an existing, non-revoked lead or researcher")
        db.execute("""UPDATE credentials SET revoked=? WHERE revoked IS NULL AND
                    id IN (SELECT id FROM agent_keys WHERE issuer=?)""", (now, token_id))
    return token


def revoke(path, token_id):
    with transaction(path) as db:
        check_mode(db, True)
        now = time.time()
        result = db.execute("UPDATE credentials SET revoked=? WHERE id=? AND revoked IS NULL",
                            (now, token_id))
        if not result.rowcount:
            raise ValueError("No active credential with that ID")
        db.execute("""UPDATE credentials SET revoked=? WHERE revoked IS NULL AND
                    id IN (SELECT id FROM agent_keys WHERE issuer=?)""", (now, token_id))
        release_owned(db, token_id, now, "Credential revoked. Task reopened.")


@contextmanager
def authorized(path, authorization=None, shared=True, *, stage_access=False, dashboard_access=False,
               studio_access=False):
    """Authorize and mutate in one transaction, including when revocation races a claim."""
    with transaction(path) as db:
        check_mode(db, shared)
        if not shared:
            yield db, LOCAL.copy()
            return
        method, _, token = (authorization or "").partition(" ")
        if studio_access and method.lower() == "bearer" and token.startswith("ros_studio_"):
            import managed_auth
            if not re.fullmatch(managed_auth.TOKEN, token):
                raise Problem(401, "Invalid Studio session")
            row = managed_auth.member(db, token, time.time())
            if not row:
                raise Problem(401, "Studio sign-in expired. Sign in again.")
            yield db, dict(zip(("id", "project", "name", "role"), row))
            return
        if (dashboard_access and method.lower() == "bearer"
                and re.fullmatch(r"ros_view_[A-Za-z0-9_-]{43}", token)):
            import dashboard
            row = dashboard.member(db, token, time.time())
            if not row:
                raise Problem(401, "Dashboard session expired. Sign in again.")
            yield db, dict(zip(("id", "project", "name", "role"), row))
            return
        if (dashboard_access and method.lower() == "bearer"
                and re.fullmatch(r"ros_web_[A-Za-z0-9_-]{43}", token)):
            import google_identity
            row = google_identity.member(db, token, time.time())
            if not row:
                raise Problem(401, "Dashboard sign-in expired. Sign in again.")
            yield db, dict(zip(("id", "project", "name", "role"), row))
            return
        if method.lower() != "bearer" or not re.fullmatch(r"ros_(?:agent_)?[A-Za-z0-9_-]{43}", token):
            raise Problem(401, "A valid project token is required")
        now = time.time()
        row = db.execute("""SELECT id,project,name,role FROM credentials
                            WHERE digest=? AND revoked IS NULL AND expires>?""",
                         (digest(token), now)).fetchone()
        if not row:
            raise Problem(401, "A valid project token is required")
        actor = dict(zip(("id", "project", "name", "role"), row))
        scope = db.execute("SELECT scope FROM agent_keys WHERE id=?", (actor["id"],)).fetchone()
        if len(token) > 47 and not scope:
            raise Problem(401, "Unknown agent scope")
        if scope:
            if not stage_access:
                raise Problem(403, "Agent keys can only work assigned stages")
            actor["scope"] = json.loads(scope[0])
        expired = db.execute("""SELECT DISTINCT owner FROM tasks JOIN credentials
                                ON credentials.id=tasks.owner
                                WHERE tasks.project=? AND credentials.expires<=?""",
                             (actor["project"], now)).fetchall()
        for (owner,) in expired:
            release_owned(db, owner, now, "Credential expired. Task reopened.")
        yield db, actor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    actions = parser.add_subparsers(dest="command", required=True)
    add = actions.add_parser("issue", help="Print a new token once. Store it securely.")
    add.add_argument("--project", required=True)
    add.add_argument("--role", choices=ROLES, required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--days", type=int, default=30)
    actions.add_parser("list").add_argument("--project")
    rotate = actions.add_parser("rotate-member", help="Replace a member key and preserve their private sessions")
    rotate.add_argument("token_id", type=int)
    rotate.add_argument("--days", type=int, default=30)
    actions.add_parser("revoke").add_argument("token_id", type=int)
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "issue":
        print(issue(args.db, args.project, args.name, args.role, args.days))
    elif args.command == "rotate-member":
        print(rotate_member(args.db, args.token_id, args.days))
    elif args.command == "revoke":
        revoke(args.db, args.token_id)
    else:
        with transaction(args.db) as db:
            check_mode(db, True)
            print("ID\tPROJECT\tNAME\tROLE\tEXPIRES (UTC)\tSTATE")
            for row in db.execute("""SELECT id,project,name,role,expires,revoked FROM credentials
                                     WHERE ? IS NULL OR project=? ORDER BY id""",
                                  (args.project, args.project)):
                deadline = datetime.fromtimestamp(row[4], timezone.utc).isoformat()
                state = "revoked" if row[5] else "expired" if row[4] <= time.time() else "active"
                print(*row[:4], deadline, state, sep="\t")


if __name__ == "__main__":
    try:
        main()
    except (Problem, ValueError, sqlite3.Error, OverflowError) as error:
        raise SystemExit(str(error)) from None
