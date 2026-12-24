"""Invite-only Supabase Auth and revocable, scoped Research Studio sessions."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
import secrets
import sqlite3
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

from lab_access import Problem, authorized, check_mode, digest, transaction

BASE = "/api/managed"
TOKEN = r"ros_studio_[A-Za-z0-9_-]{43}"


def config():
    url = os.environ.get("RESEARCH_OS_SUPABASE_URL", "").removesuffix("/")
    key = os.environ.get("RESEARCH_OS_SUPABASE_KEY", "")
    # This value is public. Never return a service-role JWT, server key or URL
    # containing user info. Only send access tokens to the configured project.
    if (re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", url)
            and re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{8,256}", key)):
        return url, key
    return None


def connect_src():
    settings = config()
    return settings[0] if settings else ""


def _schema(db):
    check_mode(db, True)
    db.execute("""CREATE TABLE IF NOT EXISTS managed_invites(
        member INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, subject TEXT UNIQUE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS managed_activation(
        member INTEGER PRIMARY KEY, credential BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS studio_sessions(
        digest BLOB PRIMARY KEY, member INTEGER NOT NULL, credential BLOB NOT NULL,
        subject TEXT, expires REAL NOT NULL)""")


def _email(value):
    if (not isinstance(value, str) or not value.isascii() or not value.isprintable()
            or len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value)):
        raise Problem(400, "Enter a valid email address")
    return value.lower()


def _credential(db, member, now):
    row = db.execute("""SELECT digest,expires FROM credentials WHERE id=? AND revoked IS NULL
        AND expires>? AND role IN ('lead','researcher')
        AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=credentials.id)""", (member, now)).fetchone()
    if not row:
        raise Problem(403, "An active personal lab membership is required")
    return row


def enroll(path, member, email):
    """Only the database operator can associate an identity with lab access."""
    with transaction(path) as db:
        _schema(db)
        if email is None:
            db.execute("DELETE FROM managed_activation WHERE member=?", (member,))
            db.execute("DELETE FROM managed_invites WHERE member=?", (member,))
            db.execute("DELETE FROM studio_sessions WHERE member=? AND subject IS NOT NULL", (member,))
            return
        _credential(db, member, time.time())
        try:
            db.execute("INSERT INTO managed_invites(member,email) VALUES(?,?)", (member, _email(email)))
        except sqlite3.IntegrityError:
            raise Problem(409, "Already invited. Unlink explicitly before changing access.") from None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _user(settings, access_token):
    url, key = settings
    req = Request(url + "/auth/v1/user", headers={"apikey": key, "Authorization": "Bearer " + access_token})
    try:
        with build_opener(ProxyHandler({}), _NoRedirect()).open(req, timeout=10) as res:
            if res.status != 200:
                raise Problem(401, "Sign-in could not be verified")
            return json.loads(res.read(256 * 1024))
    except HTTPError as exc:
        exc.close()
        if exc.code == 429 or exc.code >= 500:
            raise Problem(503, "The sign-in service is temporarily unavailable") from None
        raise Problem(401, "Sign-in could not be verified") from None
    except (ValueError, RecursionError, OSError):
        raise Problem(503, "The sign-in service is temporarily unavailable") from None


def _identity(settings, data):
    if (not isinstance(data, dict) or set(data) != {"access_token"}
            or not isinstance(data["access_token"], str)
            or not re.fullmatch(r"[A-Za-z0-9._-]{1,16384}", data["access_token"])):
        raise Problem(400, "Expected a Supabase access token")
    # Verify with Auth outside the SQLite write lock. Do not trust user_metadata,
    # a client-provided subject, pending email addresses or phone confirmation.
    user = _user(settings, data["access_token"])
    invalid = Problem(401, "Sign in with your confirmed email after completing any email change")
    if (not isinstance(user, dict) or user.get("is_anonymous", False) is not False
            or user.get("new_email") or user.get("email_change")
            or user.get("role") != "authenticated"):
        raise invalid
    try:
        subject = str(UUID(user["id"]))
        confirmed = datetime.fromisoformat(user["email_confirmed_at"])
        if confirmed.tzinfo is None or confirmed > datetime.now(timezone.utc):
            raise invalid
        return _email(user["email"]), settings[0] + "#" + subject
    except (KeyError, ValueError, TypeError, AttributeError, Problem):
        raise invalid from None


def _issue(db, member, subject=None):
    _schema(db)
    now = time.time()
    original, expiry = _credential(db, member, now)
    days = os.environ.get("RESEARCH_OS_STUDIO_SESSION_DAYS", "30")
    if not re.fullmatch(r"[1-9][0-9]{0,2}", days) or int(days) > 365:
        raise Problem(503, "Check the configured Studio session lifetime")
    expires = min(expiry, now + int(days) * 86400)
    token = "ros_studio_" + secrets.token_urlsafe(32)
    db.execute("DELETE FROM studio_sessions WHERE expires<=?", (now,))
    db.execute("INSERT INTO studio_sessions VALUES(?,?,?,?,?)", (digest(token), member, original, subject, expires))
    return dict(token=token, expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat())


def member(db, token, now):
    _schema(db)
    settings = config()
    return db.execute("""SELECT c.id,c.project,c.name,c.role FROM credentials c
        JOIN studio_sessions s ON s.member=c.id AND s.credential=c.digest
        LEFT JOIN managed_invites m ON m.member=c.id
        WHERE s.digest=? AND s.expires>? AND c.expires>? AND c.revoked IS NULL
        AND c.role IN ('lead','researcher')
        AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=c.id)
        AND (s.subject IS NULL OR (s.subject=m.subject AND instr(s.subject,?)=1
            AND EXISTS(SELECT 1 FROM managed_activation WHERE member=c.id AND credential=c.digest)))""",
        (digest(token), now, now, settings[0]+"#" if settings else None)).fetchone()


def dispatch(path, route, data, authorization, shared):
    settings = config() if shared else None
    if route == BASE and data is None:
        url, key = settings or ("", "")
        result = dict(enabled=bool(settings), url=url, publishableKey=key)
        if settings and os.environ.get("RESEARCH_OS_MAGIC_LINK") == "1":
            result["magicLink"] = True
        return result
    if shared and route == BASE + "/session" and data == {}:
        with authorized(path, authorization, True) as (db, actor):
            return _issue(db, actor["id"])
    if settings and route == BASE + "/exchange" and data is not None:
        email, subject = _identity(settings, data)
        with transaction(path) as db:
            _schema(db)
            try:
                row = db.execute("""UPDATE managed_invites SET subject=?
                    WHERE email=? AND (subject IS NULL OR subject=?) RETURNING member""",
                    (subject, email, subject)).fetchone()
            except sqlite3.IntegrityError:
                row = None
            if not row:
                raise Problem(403, "Ask your lab administrator to invite this account")
            # A valid provider identity alone cannot activate an invitation.
            # Raising rolls back the pending subject pin in this transaction.
            current, _ = _credential(db, row[0], time.time())
            active = db.execute("SELECT 1 FROM managed_activation WHERE member=? AND credential=?",
                                (row[0], current)).fetchone()
            if not active or authorization:
                if not authorization:
                    raise Problem(428, "Enter your personal lab token to activate this invitation")
                scheme, _, key = authorization.partition(" ")
                if (scheme.lower() != "bearer" or not re.fullmatch(r"ros_[A-Za-z0-9_-]{43}", key)
                        or not secrets.compare_digest(digest(key), current)):
                    raise Problem(403, "Use the personal lab token for this membership")
                db.execute("INSERT OR REPLACE INTO managed_activation VALUES (?,?)", (row[0], current))
            return _issue(db, row[0], subject)
    if shared and route == BASE + "/logout" and data == {}:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not re.fullmatch(TOKEN, token):
            raise Problem(401, "Use a Studio session")
        with transaction(path) as db:
            _schema(db)
            db.execute("DELETE FROM studio_sessions WHERE digest=?", (digest(token),))
            return {"ok": True}
    raise Problem(404, "Unknown or disabled Studio sign-in action")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    invite = sub.add_parser("invite")
    invite.add_argument("member", type=int)
    invite.add_argument("email")
    sub.add_parser("unlink").add_argument("member", type=int)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        enroll(args.db, args.member, getattr(args, "email", None))
    except (Problem, sqlite3.Error, OverflowError) as exc:
        raise SystemExit(str(exc)) from None
