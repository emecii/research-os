"""Optional, invite-only Google sign-in for the read-only Research OS dashboard."""

import argparse
import base64
from datetime import datetime, timezone
from ipaddress import ip_address
import os
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode, urlsplit

from lab_access import Problem, check_mode, digest, transaction

LOGIN_TTL = 600
SESSION_TTL = 3600
BASE = "/api/auth/google"


def _config():
    origin = os.environ.get("RESEARCH_OS_ORIGIN", "")
    client = os.environ.get("RESEARCH_OS_GOOGLE_CLIENT_ID", "")
    secret = os.environ.get("RESEARCH_OS_GOOGLE_CLIENT_SECRET", "")
    host = urlsplit(origin).hostname
    if not (host and "." in host and origin == "https://" + host and secret.strip()
            and re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client)):
        return None
    try:
        ip_address(host)
    except ValueError:
        return client, secret, origin + "/"
    return None


def _schema(db):
    check_mode(db, True)
    db.execute("""CREATE TABLE IF NOT EXISTS google_members (
        member INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, subject TEXT UNIQUE
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS google_sessions (
        digest BLOB PRIMARY KEY, member INTEGER NOT NULL, credential BLOB NOT NULL,
        expires REAL NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS google_challenges (
        state BLOB PRIMARY KEY, verifier BLOB NOT NULL, expires REAL NOT NULL
    )""")


def _email(value):
    if (not isinstance(value, str) or not value.isascii() or len(value) > 254
            or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value)):
        raise Problem(400, "Choose a Gmail or managed Google Workspace email address")
    return value.lower()


def enroll(path, member, email):
    """Only the host operator can link a Google account to a current member."""
    with transaction(path) as db:
        _schema(db)
        if email is None:
            db.execute("DELETE FROM google_members WHERE member=?", (member,))
            db.execute("DELETE FROM google_sessions WHERE member=?", (member,))
            return
        if not db.execute("""SELECT 1 FROM credentials WHERE id=? AND revoked IS NULL
                AND expires>? AND role IN ('lead','researcher')
                AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=credentials.id)""",
                          (member, time.time())).fetchone():
            raise Problem(400, "Choose an active lead or researcher")
        try:
            db.execute("INSERT INTO google_members(member,email) VALUES(?,?)",
                       (member, _email(email)))
        except sqlite3.IntegrityError:
            raise Problem(409, "Already enrolled. Unlink explicitly before changing access.") from None


def _start(path, client, redirect):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with transaction(path) as db:
        _schema(db)
        now = time.time()
        db.execute("DELETE FROM google_challenges WHERE expires<=?", (now,))
        if db.execute("SELECT count(*) FROM google_challenges").fetchone()[0] >= 2048:
            raise Problem(429, "Too many pending sign-ins. Try again later.")
        db.execute("INSERT INTO google_challenges VALUES(?,?,?)",
                   (digest(state), digest(verifier), now + LOGIN_TTL))
    params = dict(client_id=client, redirect_uri=redirect, response_type="code",
                  scope="openid email", state=state, nonce=state, prompt="select_account",
                  code_challenge_method="S256",
                  code_challenge=base64.urlsafe_b64encode(digest(verifier)).rstrip(b"=").decode())
    return dict(url="https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params),
                state=state, verifier=verifier)


def _verified(config, code, verifier):
    # Network operations must run outside the board's SQLite write transaction.
    try:
        import requests
        from google.auth.exceptions import GoogleAuthError, TransportError
        from google.auth.transport.requests import Request
        from google.oauth2.id_token import verify_oauth2_token
    except ImportError:
        raise Problem(503, "Install the server sign-in dependencies") from None
    client, secret, redirect = config
    try:
        with requests.Session() as http:
            response = http.post(
                "https://oauth2.googleapis.com/token", timeout=10, allow_redirects=False,
                data=dict(code=code, client_id=client, client_secret=secret, redirect_uri=redirect,
                          grant_type="authorization_code", code_verifier=verifier))
            if response.status_code >= 500:
                raise Problem(503, "Google is temporarily unavailable")
            if response.status_code != 200:
                raise Problem(401, "Google sign-in failed. Start again.")
            token = response.json()["id_token"]
            transport = Request(session=http)
            return verify_oauth2_token(token, lambda *a, **kw: transport(*a, timeout=10, **kw), client)
    except (requests.RequestException, TransportError):
        raise Problem(503, "Could not reach Google. Start again.") from None
    except (ValueError, TypeError, KeyError, GoogleAuthError):
        raise Problem(401, "Google could not verify this sign-in") from None


def _exchange(path, config, data):
    if (not isinstance(data, dict) or set(data) != {"state", "verifier", "code"}
            or not all(isinstance(data[k], str) for k in data)
            or not all(re.fullmatch(r"[A-Za-z0-9_-]{43}", data[k]) for k in ("state", "verifier"))
            or not 1 <= len(data["code"]) <= 4096):
        raise Problem(400, "Invalid Google sign-in response")
    state, verifier = data["state"], data["verifier"]
    with transaction(path) as db:
        _schema(db)
        consumed = db.execute("""DELETE FROM google_challenges
            WHERE state=? AND verifier=? AND expires>?""",
            (digest(state), digest(verifier), time.time()))
        if not consumed.rowcount:
            raise Problem(401, "Sign-in expired or already used. Start again.")
    claims = _verified(config, data["code"], verifier)
    subject = claims.get("sub")
    if (claims.get("nonce") != state or claims.get("email_verified") is not True
            or claims.get("azp", config[0]) != config[0]
            or not isinstance(subject, str) or not 1 <= len(subject) <= 255):
        raise Problem(401, "Google could not verify this sign-in")
    email = _email(claims.get("email"))
    if not email.endswith("@gmail.com") and not claims.get("hd"):
        raise Problem(403, "Use a Gmail or managed Google Workspace account")
    with transaction(path) as db:
        _schema(db)
        now = time.time()
        row = db.execute("""SELECT c.id,c.digest,c.expires FROM credentials c
            JOIN google_members m ON m.member=c.id
            WHERE m.email=? AND (m.subject IS NULL OR m.subject=?) AND c.revoked IS NULL
            AND c.expires>? AND c.role IN ('lead','researcher')
            AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=c.id)""",
            (email, subject, now)).fetchone()
        if not row:
            raise Problem(403, "Ask your lab administrator for dashboard access")
        try:
            db.execute("UPDATE google_members SET subject=? WHERE member=?", (subject, row[0]))
        except sqlite3.IntegrityError:
            raise Problem(403, "Ask your lab administrator for dashboard access") from None
        db.execute("DELETE FROM google_sessions WHERE expires<=?", (now,))
        expires = min(row[2], now + SESSION_TTL)
        token = "ros_web_" + secrets.token_urlsafe(32)
        db.execute("INSERT INTO google_sessions VALUES(?,?,?,?)",
                   (digest(token), row[0], row[1], expires))
    return dict(token=token, expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat())


def member(db, token, now):
    if not _config():
        return None
    _schema(db)
    return db.execute("""SELECT c.id,c.project,c.name,c.role FROM credentials c
        JOIN google_members m ON m.member=c.id
        JOIN google_sessions s ON s.member=m.member AND s.credential=c.digest
        WHERE s.digest=? AND s.expires>? AND c.expires>? AND c.revoked IS NULL
        AND c.role IN ('lead','researcher') AND m.subject IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM agent_keys WHERE id=c.id)""",
        (digest(token), now, now)).fetchone()


def dispatch(path, route, data, authorization, shared):
    config = _config() if shared else None
    if route == BASE and data is None:
        return {"enabled": bool(config)}
    if not config:
        raise Problem(404, "Google sign-in unavailable")
    if route == BASE + "/start" and data == {}:
        return _start(path, config[0], config[2])
    if route == BASE + "/exchange" and data is not None:
        return _exchange(path, config, data)
    if route == BASE + "/logout" and data == {}:
        method, _, token = (authorization or "").partition(" ")
        if method.lower() != "bearer" or not re.fullmatch(r"ros_web_[A-Za-z0-9_-]{43}", token):
            raise Problem(401, "Use a dashboard session")
        with transaction(path) as db:
            _schema(db)
            db.execute("DELETE FROM google_sessions WHERE digest=?", (digest(token),))
        return {"ok": True}
    raise Problem(404, "Unknown Google sign-in action")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--member", required=True, type=int)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--email")
    action.add_argument("--unlink", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        enroll(args.db, args.member, args.email)
    except (Problem, sqlite3.Error) as exc:
        raise SystemExit(str(exc)) from None
