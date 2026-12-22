"""Single-user, loopback-only task board. Start with python3 server.py."""
import argparse
import hashlib
import json
import mimetypes
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import urlsplit

STATIC = Path(__file__).resolve().parent / "static"
LEASE_SECONDS = 30 * 60
MAX_BODY = 512 * 1024


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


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


def event(task, message, now):
    task["events"].append({
        "message": message,
        "at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
    })


def create(db, data, now):
    if data.keys() - {"title", "description", "criteria", "model"}:
        raise Problem(400, "Unsupported task fields. Only title, description, criteria and model are accepted.")
    task = dict(title=field(data, "title", 300),
                description=field(data, "description", 100000),
                criteria=strings(data, "criteria", 1),
                model=field(data, "model", 200),
                status="open", worker="", run_model="", findings="", artifacts=[], events=[], submissions=[])
    event(task, "Task posted", now)
    task["id"] = db.execute("INSERT INTO tasks(payload) VALUES ('{}')").lastrowid
    save(db, task)
    return task


def save(db, task, digest=None, expiry=None):
    db.execute("UPDATE tasks SET payload=?, digest=?, expiry=? WHERE id=?",
               (json.dumps(task), digest, expiry, task["id"]))


def expire(db, now):
    for (payload,) in db.execute("SELECT payload FROM tasks WHERE expiry<=?", (now,)).fetchall():
        task = json.loads(payload)
        event(task, f"Lease expired for {task['worker']}. Task reopened.", now)
        task.update(status="open", worker="", run_model="")
        save(db, task)


def lease_digest(key):
    return hashlib.sha256(key.encode()).digest()


def transition(db, task_id, action, data, now):
    row = db.execute("SELECT payload, digest FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not row:
        raise Problem(404, "Unknown task")
    task, digest = json.loads(row[0]), row[1]
    required = {"claim": "open", "progress": "running", "submit": "running",
                "release": "running", "accept": "review", "reopen": "review"}
    if action not in required:
        raise Problem(404, "Unknown action")
    if task["status"] != required[action]:
        raise Problem(409, f"Cannot {action} a task in state {task['status']}")

    if action == "claim":
        model = field(data, "model", 200)
        if task["model"] not in ("any", model):
            raise Problem(409, "Worker model does not match task")
        worker = field(data, "worker", 200)
        task.update(status="running", worker=worker, run_model=model)
        event(task, f"Claimed by {worker} ({model})", now)
        key = secrets.token_urlsafe(32)
        save(db, task, lease_digest(key), now + LEASE_SECONDS)
        return {**task, "lease": key}

    if task["status"] == "running":
        if not secrets.compare_digest(digest, lease_digest(field(data, "lease", 256))):
            raise Problem(403, "Invalid lease")
        if action == "progress":
            event(task, field(data, "message"), now)
            save(db, task, digest, now + LEASE_SECONDS)
            return task
        if action == "submit":
            task.update(status="review", findings=field(data, "findings", 200000),
                        artifacts=artifacts(data))
            event(task, "Findings submitted for review", now)
            task["submissions"].append({
                "worker": task["worker"], "model": task["run_model"],
                "findings": task["findings"], "artifacts": task["artifacts"],
                "at": task["events"][-1]["at"],
            })
        else:
            task.update(status="open", worker="", run_model="")
            event(task, "Released: " + field(data, "message"), now)
    else:
        note = field(data, "message") if data.get("message") else ""
        if action == "accept":
            task["status"] = "accepted"
            message = "Findings accepted"
        else:
            task.update(status="open", worker="", run_model="", findings="", artifacts=[])
            message = "Task reopened"
        event(task, message + (f": {note}" if note else ""), now)

    save(db, task)
    return task


def tasks(path, route, data=None):
    # Serialize state checks with writes so two workers cannot win one claim.
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        expire(db, now)
        if route == "/api/tasks":
            if data is None:
                rows = db.execute("SELECT payload FROM tasks ORDER BY id DESC")
                return [json.loads(row[0]) for row in rows]
            return create(db, data, now)
        parts = route.split("/")
        if (data is None or len(parts) != 5 or parts[:3] != ["", "api", "tasks"]
                or len(parts[3]) > 18 or not parts[3].isdecimal()):
            raise Problem(404, "Unknown route")
        return transition(db, int(parts[3]), parts[4], data, now)


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, body, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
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
            json.dumps(data, ensure_ascii=False).encode()
        except (ValueError, RecursionError):
            raise Problem(400, "Invalid JSON") from None
        if not isinstance(data, dict):
            raise Problem(400, "Expected a JSON object")
        return data

    def request_task(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        if host not in (f"localhost:{port}", f"127.0.0.1:{port}"):
            raise Problem(403, "Invalid host")
        if self.headers.get("Origin", f"http://{host}") != f"http://{host}":
            raise Problem(403, "Invalid origin")
        route = self.path.partition("?")[0]
        if self.command == "GET" and not route.startswith("/api/"):
            name = route.removeprefix("/").removeprefix("static/") or "index.html"
            file = (STATIC / name).resolve()
            if not file.is_relative_to(STATIC.resolve()) or not file.is_file():
                raise Problem(404, "File missing")
            return self.send_body(200, file.read_bytes(),
                                  mimetypes.guess_type(name)[0] or "application/octet-stream")
        data = self.read_json() if self.command == "POST" else None
        result = tasks(self.server.db, route, data)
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


def make_server(port, db):
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY, payload TEXT NOT NULL, digest BLOB, expiry REAL
        )""")
    server = LocalServer(("127.0.0.1", port), Handler)
    server.db = db
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="research.db")
    args = parser.parse_args()
    with make_server(args.port, args.db) as httpd:
        print(f"Research OS at http://127.0.0.1:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
