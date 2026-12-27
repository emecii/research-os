"""Loopback server for local and authenticated boards. Start with python3 server.py."""
import argparse
import hashlib
import json
import mimetypes
import os
import secrets
import sqlite3
import time
from lab_access import Problem, authorized, initialize, LOCAL
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import urlsplit

STATIC = Path(__file__).resolve().parent / "static"
LEASE_SECONDS = 30 * 60
MAX_BODY = 512 * 1024


def field(data, name, limit=4096):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Problem(400, f"{name} must be nonempty text up to {limit} characters")
    return value.strip()


def strings(data, name, minimum=0):
    values = data.get(name, [])
    if not isinstance(values, list) or not minimum <= len(values) <= 50:
        raise Problem(400, f"{name} requires {minimum} to 50 entries")
    return [field({name: value}, name) for value in values]


def artifacts(data):
    urls = strings(data, "artifacts")
    for url in urls:
        try:
            parts = urlsplit(url)
            if (parts.scheme in ("http", "https") and parts.hostname and
                    parts.username is None and not any(c.isspace() for c in url)
                    and "\\" not in url and parts.port != 0):
                continue
        except ValueError:
            pass
        raise Problem(400, "Artifacts must be HTTP(S) URLs without credentials")
    return urls


def event(task, message, now, actor=None, kind="system"):
    task["events"].append({
        "message": message, "kind": kind,
        "actor": actor["name"] if actor else "System",
        "actor_id": actor["id"] if actor else None,
        "at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
    })


def create(db, data, now, actor=LOCAL):
    if data.keys() - {"title", "description", "criteria", "model"}:
        raise Problem(400, "Unsupported task fields. Only title, description, criteria and model are accepted.")
    task = dict(title=field(data, "title", 300),
                description=field(data, "description", 100000),
                criteria=strings(data, "criteria", 1),
                model=field(data, "model", 200),
                status="open", worker="", run_model="", findings="", artifacts=[], events=[], submissions=[])
    event(task, "Task posted", now, actor, "create")
    task["id"] = db.execute("INSERT INTO tasks(payload, project) VALUES ('{}', ?)",
                            (actor["project"],)).lastrowid
    save(db, task)
    return task


def save(db, task, digest=None, expiry=None, owner=None):
    db.execute("UPDATE tasks SET payload=?, digest=?, expiry=?, owner=? WHERE id=?",
               (json.dumps(task), digest, expiry, owner, task["id"]))


def expire(db, now, project):
    for (payload,) in db.execute("SELECT payload FROM tasks WHERE project=? AND expiry<=?",
                                 (project, now)).fetchall():
        task = json.loads(payload)
        event(task, f"Lease expired for {task['worker']}. Task reopened.", now)
        task.update(status="open", worker="", run_model="")
        save(db, task)


def lease_digest(key):
    return hashlib.sha256(key.encode()).digest()


ACTION_FIELDS = {
    "claim": {"worker", "model"}, "progress": {"lease", "message"},
    "submit": {"lease", "findings", "artifacts"}, "release": {"lease", "message"},
    "accept": {"message"}, "reopen": {"message"}, "comment": {"message"},
    "cancel": {"message"},
}


def transition(db, task_id, action, data, now, actor=LOCAL):
    row = db.execute("SELECT payload,digest,expiry,owner FROM tasks WHERE id=? AND project=?",
                     (task_id, actor["project"])).fetchone()
    if not row or action not in ACTION_FIELDS:
        raise Problem(404, "Unknown task or action")
    if data.keys() - ACTION_FIELDS[action]:
        raise Problem(400, "Unsupported action fields")
    payload, digest, expiry, owner = row
    task = json.loads(payload)
    required = {"claim": "open", "progress": "running", "submit": "running",
                "release": "running", "accept": "review", "reopen": "review"}
    if action == "comment":
        event(task, field(data, "message"), now, actor, action)
        save(db, task, digest, expiry, owner)
        return task
    if action == "cancel":
        if task["status"] not in ("open", "running", "review"):
            raise Problem(409, "Task already closed")
        task["status"] = "cancelled"
        note = field(data, "message") if data.get("message") else ""
        event(task, "Task cancelled" + (f": {note}" if note else ""), now, actor, action)
        save(db, task)
        return task
    if task["status"] != required[action]:
        raise Problem(409, f"Cannot {action} a task in state {task['status']}")

    if action == "claim":
        model = field(data, "model", 200)
        if task["model"] not in ("any", model):
            raise Problem(409, "Worker model does not match task")
        worker = field(data, "worker", 200)
        task.update(status="running", worker=worker, run_model=model)
        event(task, f"Claimed by {worker} ({model})", now, actor, action)
        key = secrets.token_urlsafe(32)
        save(db, task, lease_digest(key), now + LEASE_SECONDS, actor["id"])
        return {**task, "lease": key}

    if task["status"] == "running":
        if owner != actor["id"] or expiry <= now:
            raise Problem(403, "Invalid lease")
        if not secrets.compare_digest(digest, lease_digest(field(data, "lease", 256))):
            raise Problem(403, "Invalid lease")
        if action == "progress":
            event(task, field(data, "message"), now, actor, action)
            save(db, task, digest, now + LEASE_SECONDS, actor["id"])
            return task
        if action == "submit":
            task.update(status="review", findings=field(data, "findings", 200000),
                        artifacts=artifacts(data))
            event(task, "Findings submitted for review", now, actor, action)
            task["submissions"].append({
                "worker": task["worker"], "model": task["run_model"],
                "actor": actor["name"], "actor_id": actor["id"],
                "findings": task["findings"], "artifacts": task["artifacts"],
                "at": task["events"][-1]["at"],
            })
        else:
            task.update(status="open", worker="", run_model="")
            event(task, "Released: " + field(data, "message"), now, actor, action)
    else:
        note = field(data, "message") if data.get("message") else ""
        if action == "accept":
            task["status"] = "accepted"
            message = "Findings accepted"
        else:
            task.update(status="open", worker="", run_model="", findings="", artifacts=[])
            message = "Task reopened"
        event(task, message + (f": {note}" if note else ""), now, actor, action)

    save(db, task)
    return task


def tasks(path, route, data=None, authorization=None, shared=False):
    if route == "/api/review":
        # A review link never establishes a lab principal.
        import publication
        return publication.guest(path, data, authorization, shared)
    if route == "/api/managed" or route.startswith("/api/managed/"):
        import managed_auth
        return managed_auth.dispatch(path, route, data, authorization, shared)
    if route.startswith("/api/auth/google"):
        import google_identity
        return google_identity.dispatch(path, route, data, authorization, shared)
    if route == "/api/compare" and data is not None:
        from comparison import compare
        return compare(path, data, authorization, shared)
    if route == "/api/demo" or route.endswith("/files") or "/files/" in route:
        from evidence import dispatch
        return dispatch(path, route, data, authorization, shared)
    studio_access = ((route == "/api/dashboard/login" and data == {})
                     or (route + "/").startswith(("/api/publications/", "/api/delegations/", "/api/problems/")))
    with authorized(path, authorization, shared, stage_access=True, studio_access=studio_access,
                    dashboard_access=((data is None and route in ("/api/session", "/api/dashboard"))
                                      or (route == "/api/dashboard/logout" and data == {}))) as (db, actor):
        import pairing
        pairing.enforce(actor, route, data)
        if shared and route == "/api/dashboard/login" and data == {}:
            import dashboard
            return dashboard.signin(db, actor)
        if shared and route == "/api/dashboard/logout" and data == {}:
            import dashboard
            return dashboard.logout(db, authorization)
        if route == "/api/dashboard" and data is None:
            import dashboard
            return dashboard.overview(db, actor)
        if route == "/api/problems" or route.startswith("/api/problems/"):
            import problems
            return problems.dispatch(db, actor, route, data)
        if route == "/api/delegations" or route.startswith("/api/delegations/"):
            import delegations
            return delegations.dispatch(db, actor, route, data)
        if route == "/api/publications" or route.startswith("/api/publications/"):
            import publication
            return publication.dispatch(db, actor, route, data)
        if route == "/api/capacity":
            import capacity
            return capacity.dispatch(db, actor, route, data)
        if route == "/api/sessions" or route.startswith("/api/sessions/"):
            if route.endswith(("/key", "/disconnect")):
                return pairing.session_key(db, actor, route, data, shared)
            import sessions
            return sessions.dispatch(db, actor, route, data)
        if route == "/api/handoffs" or route.startswith("/api/handoffs/"):
            import handoffs
            return handoffs.dispatch(db, actor, route, data)
        if route == "/api/agent-keys" or route.startswith("/api/agent-keys/"):
            return pairing.dispatch(db, actor, route, data, shared)
        if route == "/api/harnesses" or route.startswith("/api/harnesses/"):
            import harness_store
            result = harness_store.dispatch(db, actor, route, data)
            if data is not None and route.endswith("/revoke"):
                from objectives import stop_revoked
                stop_revoked(db, actor["project"], result["id"])
            return result
        if route == "/api/knowledge" or route.startswith("/api/knowledge/"):
            import knowledge
            return knowledge.dispatch(db, actor, route, data)
        if route == "/api/workers/usage" and data is None:
            from fleet_usage import daily_summary
            return daily_summary(db, actor, shared)
        if route.startswith(("/api/objectives", "/api/workers", "/api/budget")):
            from objectives import dispatch
            return dispatch(db, actor, route, data, shared)
        if route == "/api/session" and data is None:
            return {key: actor[key] for key in ("project", "name", "role", "scope") if key in actor}
        now = time.time()
        expire(db, now, actor["project"])
        if route == "/api/tasks":
            if data is None:
                rows = db.execute("SELECT payload FROM tasks WHERE project=? ORDER BY id DESC",
                                  (actor["project"],))
                return [json.loads(row[0]) for row in rows]
            if actor["role"] == "worker":
                raise Problem(403, "Only researchers and leads may post tasks")
            return create(db, data, now, actor)
        parts = route.split("/")
        if (data is None or len(parts) != 5 or parts[:3] != ["", "api", "tasks"]
                or len(parts[3]) > 18 or not parts[3].isdecimal()):
            raise Problem(404, "Unknown route")
        action = parts[4]
        if action in ("accept", "reopen", "cancel") and actor["role"] != "lead":
            raise Problem(403, "Lead access required")
        if action == "comment" and actor["role"] == "worker":
            raise Problem(403, "Workers can post progress on their own claims")
        return transition(db, int(parts[3]), action, data, now, actor)


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # Passwordless callbacks include a single-use authorization code.
        path = getattr(self, "path", "").partition("?")[0]
        self.log_message('"%s %s" %s %s', self.command, path, code, size)

    def send_body(self, status, body, mime="application/json"):
        self.send_response(status)
        if mime == "application/zip":
            self.send_header("Content-Disposition", 'attachment; filename="agent.pyz"')
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        policy = ("default-src 'self'; object-src 'none'; base-uri 'none'; "
                  "frame-ancestors 'none'; form-action 'self'")
        if self.server.shared:
            import managed_auth
            origin = managed_auth.connect_src()
            if origin:
                policy += "; connect-src 'self' " + origin
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Expected application/json")
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 9 or int(length) > MAX_BODY:
            raise Problem(413, "Invalid or excessive content length")
        try:
            data = json.loads(self.rfile.read(int(length)).decode())
            json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
        except (ValueError, RecursionError):
            raise Problem(400, "Invalid JSON") from None
        if not isinstance(data, dict):
            raise Problem(400, "Expected a JSON object")
        return data

    def request_task(self):
        port = self.server.server_port
        if any(len(self.headers.get_all(name, [])) > 1 for name in
               ("Host", "Origin", "Authorization", "Content-Length", "Content-Type")):
            raise Problem(400, "Duplicate request headers")
        host = self.headers.get("Host")
        origin = self.server.origin
        hosts = (urlsplit(origin).netloc,) if origin else (f"localhost:{port}", f"127.0.0.1:{port}")
        if host not in hosts:
            raise Problem(403, "Invalid host")
        expected = origin or f"http://{host}"
        if self.headers.get("Origin", expected) != expected:
            raise Problem(403, "Invalid origin")
        route = self.path.partition("?")[0]
        if self.command == "GET" and not route.startswith("/api/"):
            if route == "/agent.pyz":
                from pairing import runner
                return self.send_body(200, runner(), "application/zip")
            name = route.removeprefix("/").removeprefix("static/") or "index.html"
            file = (STATIC / name).resolve()
            if not file.is_relative_to(STATIC.resolve()) or not file.is_file():
                raise Problem(404, "File missing")
            return self.send_body(200, file.read_bytes(),
                                  mimetypes.guess_type(name)[0] or "application/octet-stream")
        data = self.read_json() if self.command == "POST" else None
        result = tasks(self.server.db, route, data, self.headers.get("Authorization"),
                       self.server.shared)
        status = 201 if data is not None and route == "/api/tasks" else 200
        self.send_body(status, json.dumps(result).encode())

    def do_GET(self):
        try:
            self.request_task()
        except Problem as exc:
            self.send_body(exc.status, json.dumps({"error": str(exc)}).encode())
        except sqlite3.Error:
            self.send_body(503, b'{"error":"Task database unavailable"}')

    do_POST = do_GET


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        # The address is fixed. Avoid a reverse DNS lookup at startup.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def make_server(port, db, shared=False, origin=None):
    if origin:
        parsed = urlsplit(origin)
        if (not shared or parsed.scheme != "https" or not parsed.hostname
                or parsed.username is not None or origin != f"https://{parsed.netloc}"):
            raise ValueError("An HTTPS origin without a trailing slash requires shared mode")
    initialize(db, shared)
    server = LocalServer(("127.0.0.1", port), Handler)
    server.db, server.shared, server.origin = db, shared, origin
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="research.db")
    parser.add_argument("--shared", action="store_true", help="Require project tokens")
    parser.add_argument("--origin", help="Exact HTTPS origin for a trusted reverse proxy")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        server = make_server(args.port, args.db, args.shared, args.origin)
    except (Problem, ValueError) as error:
        parser.error(str(error))
    with server as httpd:
        address = args.origin or f"http://127.0.0.1:{httpd.server_port}"
        print(f"Research OS at {address}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
