"""Personal lab delegation. Authentication and mutations use one board transaction."""

import hashlib
import json
import math
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import UUID

from lab_access import Problem
from sessions import _member, _text


ROOT = "/api/delegations"
PROVIDERS = ("codex", "claude", "copilot")
CREATE = {"id", "title", "description", "criteria", "context", "assignee", "provider",
          "budget", "dependsOn", "target"}
ACTIONS = {
    "claim": ({"open"}, {"provider", "target"}),
    "pause": ({"running"}, set()),
    "resume": ({"paused"}, set()),
    "progress": ({"running"}, set()),
    "release": ({"running", "paused"}, set()),
    "submit": ({"running", "paused"}, {"findings", "evidence", "artifacts"}),
    "accept": ({"review"}, set()),
    "changes": ({"review"}, set()),
    "cancel": ({"open", "blocked", "running", "paused", "review"}, set()),
}


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS studio_delegations (
        project TEXT NOT NULL, id TEXT NOT NULL, creator INTEGER NOT NULL,
        fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(project,id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS studio_actions (
        project TEXT NOT NULL, actor INTEGER NOT NULL, request TEXT NOT NULL,
        fingerprint TEXT NOT NULL, PRIMARY KEY(project,actor,request))""")


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _uuid(value):
    if isinstance(value, str) and len(value) == 36:
        try:
            canonical = str(UUID(value))
            if canonical == value.lower():
                return canonical
        except ValueError:
            pass
    raise Problem(400, "Use a hyphenated UUID")


def _array(values, minimum=0):
    if not isinstance(values, list) or not minimum <= len(values) <= 20:
        raise Problem(400, f"Expected a list with {minimum} to 20 entries")
    return values


def _url(value):
    value = _text(value, "artifact URL", 2048)
    try:
        parts = urlsplit(value)
        if (parts.scheme in ("http", "https") and parts.hostname and parts.username is None
                and parts.port != 0 and "\\" not in value and value.isprintable()
                and not any(c.isspace() for c in value)):
            return value
    except ValueError:
        pass
    raise Problem(400, "Use HTTP(S) artifact links without embedded credentials")


def _stamp(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def _record(task, actor, action, message, now):
    task["revision"] += 1
    task["events"].append(dict(action=action, message=message, name=actor["name"],
                               member=actor["id"], at=_stamp(now)))
    task["updatedAt"] = _stamp(now)


def _members(db, actor, now):
    rows = db.execute("""SELECT id,name FROM credentials WHERE project=?
        AND revoked IS NULL AND expires>? AND role IN ('lead','researcher')
        AND NOT EXISTS (SELECT 1 FROM agent_keys WHERE agent_keys.id=credentials.id)
        ORDER BY name,id""", (actor["project"], now))
    return {ident: name for ident, name in rows}


def _new(data, actor, now):
    if not isinstance(data, dict) or data.keys() - CREATE:
        raise Problem(400, "Unsupported delegation fields")
    ident = _uuid(data.get("id"))
    provider = data.get("provider", "any")
    if provider not in (*PROVIDERS, "any"):
        raise Problem(400, "Choose codex, claude, copilot or any")
    target = data.get("target", "member")
    if target not in ("member", "agent"):
        raise Problem(400, "Choose a lab member or the cloud agent queue")
    assignee = data.get("assignee")
    if target == "agent" and assignee is not None:
        raise Problem(400, "Cloud agent requests cannot name a personal assignee")
    if assignee is not None and (type(assignee) is not int or assignee <= 0 or assignee == actor["id"]):
        raise Problem(400, "Choose another lab member")
    budget = data.get("budget", 30)
    if type(budget) is not int or not 1 <= budget <= 1440:
        raise Problem(400, "Choose 1–1440 active minutes")
    deps = [_uuid(key) for key in _array(data.get("dependsOn", []))]
    if ident in deps or len(set(deps)) != len(deps):
        raise Problem(400, "Dependencies must be distinct other tasks")
    fields = dict(id=ident, title=_text(data.get("title"), "title", 300),
                  description=_text(data.get("description"), "description", 16000),
                  context=_text(data.get("context", ""), "context", 64000, blank=True),
                  criteria=[_text(c, "criterion", 2048) for c in _array(data.get("criteria"), 1)],
                  provider=provider, budget=budget, assignee=assignee, dependsOn=deps)
    # Keep the original member-task fingerprint for retries from earlier clients.
    if target == "agent":
        fields["target"] = target
    task = dict(fields, creator=actor["id"], owner=None, runProvider="", revision=0,
                status="blocked" if deps else "open", events=[], findings="", evidence="",
                artifacts=[], submissions=[], createdAt=_stamp(now), spent=0, started=None)
    _record(task, actor, "create", "", now)
    return task, _digest(fields)


def _get(db, project, ident):
    row = db.execute("SELECT payload FROM studio_delegations WHERE project=? AND id=?",
                     (project, ident)).fetchone()
    if row is None:
        raise Problem(404, "Unknown delegation")
    return json.loads(row[0])


def _save(db, project, task):
    db.execute("UPDATE studio_delegations SET payload=? WHERE project=? AND id=?",
               (json.dumps(task, ensure_ascii=False), project, task["id"]))


def _visible(task, member):
    # Assigned work remains private even from other leads. Open calls leave the
    # common inbox once claimed. Submission history is never put back there.
    return (member in (task["creator"], task["assignee"], task["owner"]) or
            (task["assignee"] is None and task["status"] in ("blocked", "open")))


def _remaining(task, now):
    running = max(0, now - task["started"]) if task["started"] is not None else 0
    return max(0, 60 * task["budget"] - task["spent"] - running)


def _status(task, new, now):
    if task["status"] == "running":
        task["spent"] = 60 * task["budget"] - _remaining(task, now)
    task["started"] = now if new == "running" else None
    task["status"] = new


def _refresh(db, project, task, now):
    # A stopped or disconnected contributor cannot claim more running time by
    # reconnecting. Returning already produced evidence remains possible.
    system = {"id": None, "name": "Studio"}
    if task["status"] == "running" and not _remaining(task, now):
        _status(task, "paused", now)
        _record(task, system, "pause", "Active budget reached. Return existing results.", now)
    elif task["status"] == "blocked":
        states = [_get(db, project, key)["status"] for key in task["dependsOn"]]
        if not all(status == "accepted" for status in states):
            return
        _status(task, "open", now)
        _record(task, system, "unblock", "All prerequisites accepted", now)
    else:
        return
    _save(db, project, task)


def _view(db, actor, task, now):
    member, project = actor["id"], actor["project"]
    if not _visible(task, member):
        raise Problem(404, "Unknown delegation")
    _refresh(db, project, task, now)
    result = {k: v for k, v in task.items() if k not in ("started", "spent")}
    result.setdefault("target", "member")
    remaining = _remaining(task, now)
    # A release returns only the original brief to the inbox. Keep previous
    # claimants' private progress in the creator's audit trail.
    if member != task["creator"]:
        result["events"] = [e for e in task["events"]
                            if e["member"] in (None, member, task["creator"])]
    result["remainingSeconds"] = math.ceil(remaining)
    result["deadline"] = _stamp(now + remaining) if task["status"] == "running" else None
    result["inputs"] = []
    for key in task["dependsOn"]:
        parent = _get(db, project, key)
        if parent["status"] == "accepted" and _visible(parent, member):
            result["inputs"].append({k: parent[k] for k in ("id", "title", "findings", "evidence", "artifacts")})
    return result


def _create(db, actor, batch, now):
    project = actor["project"]
    members = _members(db, actor, now)
    tasks = {}
    inserted = set()
    for data in _array(batch, 1):
        task, fingerprint = _new(data, actor, now)
        ident = task["id"]
        if ident in tasks:
            raise Problem(400, "Duplicate task in plan")
        old = db.execute("SELECT creator,fingerprint FROM studio_delegations WHERE project=? AND id=?",
                         (project, ident)).fetchone()
        if old:
            if old != (actor["id"], fingerprint):
                raise Problem(409, "Delegation ID unavailable. Choose a new ID.")
            task = _get(db, project, ident)
        else:
            if task["assignee"] is not None and task["assignee"] not in members:
                raise Problem(400, "Choose an active project member")
            inserted.add(ident)
            db.execute("INSERT INTO studio_delegations VALUES (?,?,?,?,?)",
                       (project, ident, actor["id"], fingerprint, json.dumps(task, ensure_ascii=False)))
        tasks[ident] = task

    # Earlier plans are immutable, so new cycles can only occur in this batch.
    waiting = {}
    for ident, task in tasks.items():
        for key in task["dependsOn"]:
            parent = _get(db, project, key)
            if parent["creator"] != actor["id"]:
                raise Problem(404, "Unknown prerequisite")
            if parent["status"] == "cancelled" and ident in inserted:
                raise Problem(409, "A prerequisite was cancelled")
        waiting[ident] = set(task["dependsOn"]) & tasks.keys()
    while waiting:
        ready = {key for key, deps in waiting.items() if not deps}
        if not ready:
            raise Problem(400, "A plan cannot depend on itself")
        waiting = {key: deps - ready for key, deps in waiting.items() if key not in ready}
    return [_view(db, actor, task, now) for task in tasks.values()]


def _cancel_dependents(db, actor, ident, now):
    """Blocked work cannot proceed after a prerequisite has been withdrawn."""
    children = {}
    rows = db.execute("SELECT payload FROM studio_delegations WHERE project=? AND creator=?",
                      (actor["project"], actor["id"])).fetchall()
    for (raw,) in rows:
        task = json.loads(raw)
        if task["status"] == "blocked":
            for key in task["dependsOn"]:
                children.setdefault(key, []).append(task)
    pending = [ident]
    while pending:
        for child in children.pop(pending.pop(), []):
            if child["status"] == "blocked":
                _status(child, "cancelled", now)
                _record(child, {"name": "Studio", "id": None}, "cancel",
                        "A prerequisite was cancelled", now)
                _save(db, actor["project"], child)
                pending.append(child["id"])


def _action(db, actor, ident, action, data, now):
    allowed, fields = ACTIONS[action]
    if data.keys() - fields - {"requestId", "message", "revision"}:
        raise Problem(400, "Unsupported action fields")
    project, member = actor["project"], actor["id"]
    task = _get(db, project, ident)
    if not _visible(task, member):
        raise Problem(404, "Unknown delegation")
    _refresh(db, project, task, now)
    if "requestId" in data:
        key = (project, member, _uuid(data["requestId"]))
        fingerprint = _digest([ident, action, data])
        old = db.execute("SELECT fingerprint FROM studio_actions WHERE project=? AND actor=? AND request=?",
                         key).fetchone()
        if old:
            if old[0] != fingerprint:
                raise Problem(409, "Action ID already used")
            return _view(db, actor, task, now)
        db.execute("INSERT INTO studio_actions VALUES (?,?,?,?)", (*key, fingerprint))
    if action in ("accept", "changes", "cancel"):
        if member != task["creator"]:
            raise Problem(403, "Only the delegating researcher can review or cancel")
    elif action == "claim":
        if member == task["creator"] or task["assignee"] not in (None, member):
            raise Problem(403, "A different eligible contributor must claim this task")
    elif member != task["owner"]:
        raise Problem(403, "Only the contributor can update this task")
    if "revision" in data and (type(data["revision"]) is not int or data["revision"] != task["revision"]):
        raise Problem(409, "Task changed. Refresh before continuing.")
    if task["status"] not in allowed:
        raise Problem(409, f"Cannot {action} a task in state {task['status']}")
    message = _text(data.get("message", ""), "message", 4096, blank=action not in ("progress", "changes"))
    if action == "claim":
        if data.get("target", "member") != task.get("target", "member"):
            raise Problem(409, "Claim through the matching member or cloud agent queue")
        provider = data.get("provider")
        if provider not in PROVIDERS or task["provider"] not in (provider, "any"):
            raise Problem(409, "Choose a compatible agent")
        task.update(owner=member, runProvider=provider)
        _status(task, "running", now)
    elif action == "pause":
        _status(task, "paused", now)
    elif action == "resume":
        if not _remaining(task, now):
            raise Problem(409, "No active budget left. Return existing results.")
        _status(task, "running", now)
    elif action == "release":
        if task["submissions"]:
            raise Problem(409, "Reviewed work cannot be reassigned")
        if not _remaining(task, now):
            raise Problem(409, "The approved budget was exhausted")
        task.update(owner=None, runProvider="")
        _status(task, "open", now)
    elif action == "submit":
        submission = dict(findings=_text(data.get("findings"), "findings", 64000),
                          evidence=_text(data.get("evidence"), "evidence", 64000),
                          artifacts=[_url(url) for url in _array(data.get("artifacts", []))])
        task.update(submission)
        task["submissions"].append(dict(submission, at=_stamp(now), member=member,
                                       provider=task["runProvider"], sha256=_digest(submission)))
        _status(task, "review", now)
    elif action == "changes":
        _status(task, "running" if _remaining(task, now) else "paused", now)
    elif action == "accept":
        _status(task, "accepted", now)
    elif action == "cancel":
        _status(task, "cancelled", now)
        _cancel_dependents(db, actor, ident, now)
    _record(task, actor, action, message, now)
    _save(db, project, task)
    return _view(db, actor, task, now)


def dispatch(db, actor, route, data):
    _member(actor)
    if not actor["id"]:
        raise Problem(403, "Use a personal lab credential")
    _schema(db)
    now = time.time()
    if route == ROOT:
        if data is None:
            members = _members(db, actor, now)
            rows = db.execute("SELECT payload FROM studio_delegations WHERE project=? ORDER BY rowid DESC",
                              (actor["project"],)).fetchall()
            return dict(me=dict(id=actor["id"], name=actor["name"]),
                        members=[dict(id=i, name=n) for i, n in members.items()],
                        tasks=[_view(db, actor, task, now) for (payload,) in rows
                               if _visible(task := json.loads(payload), actor["id"])])
        if set(data) == {"tasks"}:
            return {"tasks": _create(db, actor, data["tasks"], now)}
        return _create(db, actor, [data], now)[0]
    parts = route.split("/")
    if len(parts) == 4 and data is None:
        return _view(db, actor, _get(db, actor["project"], _uuid(parts[3])), now)
    if len(parts) == 5 and data is not None and parts[4] in ACTIONS:
        return _action(db, actor, _uuid(parts[3]), parts[4], data, now)
    raise Problem(404, "Unknown delegation route")
