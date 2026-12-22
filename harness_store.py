"""Project-private, version-pinned research recipes. Called inside lab_access.authorized."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timezone

if __name__ == "__main__":
    # Isolated child explicitly loads only the trusted application alongside the stdlib.
    sys.path.append(str(Path(__file__).resolve().parent))

from lab_access import Problem
from reasoning import perform

RESOURCE_DEFAULTS = {
    "license": "Project only",
    "entry_point": "research-os.objective.v1",
    "cpu_cores": 1,
    "memory_mib": 256,
}
DEFAULTS = {
    **RESOURCE_DEFAULTS,
    "version": "1.0.0",
    "timeout": 90,
    "budget": 6,
    "model": "cpu",
    "max_steps": 3,
    "literature_query": "",
    "context": "",
}
BUILTINS = (
    {
        "slug": "outlier-sensitivity",
        "title": "Outlier sensitivity",
        "description": "Test whether the direction of a difference changes after removing one maximum per group.",
        "objective": "Does the candidate reduce latency, and is the result robust to outliers?",
        "context": "Baseline: 15, 16, 15, 15, 17, 16, 15, 16\nCandidate: 11, 13, 12, 10, 11, 12, 13, 52",
    },
    {
        "slug": "sample-profiler",
        "title": "Sample profiler",
        "description": "Check count, mean, median and range for a single sample before starting a larger study.",
        "objective": "Summarize the distribution of these measurements.",
        "context": "Observations: 12, 13, 11, 14, 12, 15, 12, 13, 12, 16",
        "max_steps": 1,
        "budget": 3,
    },
    {
        "slug": "compare-two-groups",
        "title": "Compare two groups",
        "description": "Compare two independent groups and report the second mean minus the first in input units.",
        "objective": "Compare both groups and report their mean difference.",
        "context": "Control: 16, 18, 21, 17, 18\nTreatment: 17, 21, 24, 20, 23",
        "max_steps": 2,
        "budget": 4,
    },
)
SYSTEM = {"name": "Research OS", "id": -1}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _manifest(data):
    if type(data) is not dict or set(data) - (
        set(DEFAULTS) | {"slug", "title", "description", "objective"}
    ):
        raise Problem(400, "Use declarative recipe fields only")
    m = {**DEFAULTS, **data}
    limits = {
        "license": 100,
        "entry_point": 64,
        "title": 100,
        "slug": 64,
        "version": 20,
        "description": 600,
        "objective": 4000,
        "context": 32000,
        "model": 128,
        "literature_query": 300,
    }
    for key, limit in limits.items():
        value = m.get(key)
        if (
            type(value) is not str
            or len(value) > limit
            or "\0" in value
            or (key not in ("context", "literature_query") and not value.strip())
            or (
                key not in ("context", "objective", "description")
                and value
                and not value.isprintable()
            )
        ):
            raise Problem(400, f"Invalid {key}. Maximum length is {limit} characters")
        m[key] = value.strip()
    if m["entry_point"] != RESOURCE_DEFAULTS["entry_point"]:
        raise Problem(400, "Only research-os.objective.v1 is supported")
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", m["slug"]):
        raise Problem(
            400,
            "Use a lowercase slug starting with a letter, with digits or single hyphens",
        )
    if not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", m["version"]
    ):
        raise Problem(400, "Use a major.minor.patch version such as 1.0.0")
    if m["model"] == "any" or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", m["model"]
    ):
        raise Problem(400, "Specify cpu or an exact model ID")
    for key, low, high in [
        ("cpu_cores", 1, 256),
        ("memory_mib", 64, 1048576),
        ("max_steps", 1, 6),
        ("budget", 3, 15),
        ("timeout", 30 if m["literature_query"] else 10, 300),
    ]:
        if type(m[key]) is not int or not low <= m[key] <= high:
            raise Problem(400, f"{key} must be an integer between {low} and {high}")
    if m["budget"] < m["max_steps"] + 2:
        raise Problem(
            400, "Reserve at least one dispatch each for planning and verification"
        )
    return m


def _permissions(m):
    permissions = ["Read supplied context", "Submit findings"]
    if m["literature_query"]:
        permissions.append("Send approved search terms to Crossref")
    if m["model"] != "cpu":
        permissions.append("External model access · " + m["model"])
    return permissions


def _dry_run(m):
    """Exercise bounded arithmetic only. Do not pass a query, code or model to the runner."""
    if m["model"] != "cpu" or m["literature_query"]:
        return {
            "verdict": "validated",
            "summary": "Manifest checks only. No research was run.",
            "evidence": "Fields, dispatch limits and declared permissions checked. Provider and network access disabled.",
            "at": _now(),
        }
    return _sandbox([m])[0]


def _sandbox(recipes):
    payload = [
        {k: m[k] for k in ("objective", "context", "max_steps", "timeout")}
        for m in recipes
    ]
    try:
        with tempfile.TemporaryDirectory(prefix="ros-eval-") as cwd:
            process = subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve())],
                cwd=cwd,
                env={},
                input=json.dumps(payload).encode("ascii"),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=5,
                close_fds=True,
            )
        return json.loads(process.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        raise Problem(
            503, "The isolated CPU evaluation could not finish. Try again."
        ) from None


@lru_cache(maxsize=1)
def _curated_checks():
    # Cache only public static fixtures, never project inputs.
    return dict(
        zip((m["slug"] for m in BUILTINS), _sandbox([_manifest(m) for m in BUILTINS]))
    )


def _cpu_check(m):
    job = {
        "stage": "plan",
        "objective": m["objective"],
        "context": m["context"],
        "max_steps": m["max_steps"],
        "steps": [],
        "results": [],
        "index": 0,
    }
    job.update(perform(job, "cpu", "cpu", m["timeout"]))
    for index in range(len(job["steps"])):
        job.update(stage="execute", index=index)
        job["results"].append(perform(job, "cpu", "cpu", m["timeout"]))
    job.update(stage="verify", index=len(job["steps"]))
    result = perform(job, "cpu", "cpu", m["timeout"])
    return dict(**result, at=_now(), steps=job["steps"], results=job["results"])


def _digest(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _event(db, actor, hid, action):
    db.execute(
        "INSERT INTO harness_history(harness,actor_id,actor,action,at) VALUES(?,?,?,?,?)",
        (hid, actor["id"], actor["name"], action, _now()),
    )


def _insert(db, project, actor, m, builtin=False):
    # Builtin 1.0.0 predates resource declarations. Preserve the published bytes.
    original = {k: v for k, v in m.items() if not builtin or k not in RESOURCE_DEFAULTS}
    body = json.dumps(
        original, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    hid = db.execute(
        """INSERT INTO harnesses(project,slug,version,manifest,digest,status,
                        publisher_id,publisher,created_at,evaluation)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            project,
            m["slug"],
            m["version"],
            body,
            _digest(body),
            "approved" if builtin else "pending",
            actor["id"],
            actor["name"],
            _now(),
            json.dumps(_curated_checks()[m["slug"]]) if builtin else None,
        ),
    ).lastrowid
    _event(db, actor, hid, "publish")
    if builtin:
        _event(db, actor, hid, "evaluate")
        _event(db, actor, hid, "approve")
    return hid


def _schema(db, project):
    db.execute("""CREATE TABLE IF NOT EXISTS harnesses(
        id INTEGER PRIMARY KEY, project TEXT NOT NULL, slug TEXT NOT NULL,
        version TEXT NOT NULL, manifest TEXT NOT NULL, digest TEXT NOT NULL,
        status TEXT NOT NULL, publisher_id INTEGER NOT NULL, publisher TEXT NOT NULL,
        created_at TEXT NOT NULL, evaluation TEXT, UNIQUE(project,slug,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS harness_pins(
        project TEXT NOT NULL, actor_id INTEGER NOT NULL, slug TEXT NOT NULL, harness INTEGER NOT NULL,
        PRIMARY KEY(project,actor_id,slug))""")
    db.execute("""CREATE TABLE IF NOT EXISTS harness_history(
        id INTEGER PRIMARY KEY, harness INTEGER NOT NULL, actor_id INTEGER NOT NULL, actor TEXT NOT NULL,
        action TEXT NOT NULL, at TEXT NOT NULL)""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS harness_history_by_version ON harness_history(harness,id)"
    )
    for item in BUILTINS:
        if not db.execute(
            "SELECT 1 FROM harnesses WHERE project=? AND slug=? AND version=?",
            (project, item["slug"], DEFAULTS["version"]),
        ).fetchone():
            _insert(db, project, SYSTEM, _manifest(item), builtin=True)


def _get(db, actor, hid):
    if type(hid) is not int or not 0 < hid < 2**63:
        raise Problem(404, "Unknown harness")
    row = db.execute(
        """SELECT manifest,digest,status,publisher_id,publisher,created_at,evaluation,
                       EXISTS(SELECT 1 FROM harness_pins p WHERE p.project=h.project
                              AND p.actor_id=? AND p.harness=h.id)
                       FROM harnesses h WHERE project=? AND id=?""",
        (actor["id"], actor["project"], hid),
    ).fetchone()
    if not row:
        raise Problem(404, "Unknown harness")
    body, digest, status, publisher_id, publisher, at, evaluation, pin = row
    if _digest(body) != digest:
        raise Problem(409, "Stored manifest digest mismatch")
    m = {**RESOURCE_DEFAULTS, **json.loads(body)}
    events = [
        {"actor_id": aid, "actor": name, "action": action, "at": when}
        for aid, name, action, when in db.execute(
            "SELECT actor_id,actor,action,at FROM harness_history WHERE harness=? ORDER BY id",
            (hid,),
        )
    ]
    return dict(
        **m,
        id=hid,
        digest=digest,
        status=status,
        publisher=publisher,
        publisher_id=publisher_id,
        created_at=at,
        builtin=publisher_id == -1,
        installed=bool(pin),
        permissions=_permissions(m),
        evaluation=json.loads(evaluation) if evaluation else None,
        events=events,
    )


def is_active(db, project, id, digest):
    """Check the recorded approval and exact content before dispatch. Never reseed here."""
    if type(id) is not int or not 0 < id < 2**63 or not isinstance(digest, str):
        return False
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='harnesses'"
    ).fetchone():
        return False
    row = db.execute(
        "SELECT manifest FROM harnesses WHERE project=? AND id=? AND digest=? AND status='approved'",
        (project, id, digest),
    ).fetchone()
    return row is not None and _digest(row[0]) == digest


def resolve(db, actor, id):
    _schema(db, actor["project"])
    row = _get(db, actor, id)
    if row["status"] != "approved" or not row["installed"]:
        raise Problem(409, "Install an approved version before starting a study")
    return row


def dispatch(db, actor, route, data):
    project, uid = actor["project"], actor["id"]
    _schema(db, project)
    if route == "/api/harnesses" and data is None:
        rows = db.execute(
            "SELECT id FROM harnesses WHERE project=? ORDER BY id DESC", (project,)
        )
        return [_get(db, actor, hid) for (hid,) in rows]
    if data is None:
        raise Problem(404, "Unknown store route")
    if actor["role"] not in ("researcher", "lead"):
        raise Problem(403, "Only researchers and leads can change the store")
    if route == "/api/harnesses":
        m = _manifest(data)
        owner = db.execute(
            "SELECT publisher_id FROM harnesses WHERE project=? AND slug=? ORDER BY id LIMIT 1",
            (project, m["slug"]),
        ).fetchone()
        if owner and (owner[0] == -1 or (actor["role"] != "lead" and owner[0] != uid)):
            raise Problem(
                403, "Use your own slug or ask a lead to publish a new version"
            )
        if db.execute(
            "SELECT 1 FROM harnesses WHERE project=? AND slug=? AND version=?",
            (project, m["slug"], m["version"]),
        ).fetchone():
            raise Problem(409, "Version already published. Choose a new version")
        return _get(db, actor, _insert(db, project, actor, m))
    match = re.fullmatch(
        r"/api/harnesses/([0-9]{1,18})/(approve|revoke|install|uninstall|evaluate)",
        route,
    )
    if not match:
        raise Problem(404, "Unknown store route")
    if data != {}:
        raise Problem(400, "Harness actions take an empty JSON object")
    hid, action = int(match[1]), match[2]
    row = _get(db, actor, hid)
    if action in ("approve", "revoke") and actor["role"] != "lead":
        raise Problem(403, "Lead access required")
    if row["status"] == "revoked":
        raise Problem(409, "Revoked versions cannot be modified")
    if action == "evaluate":
        result = _dry_run(row)
        db.execute(
            "UPDATE harnesses SET evaluation=? WHERE id=?", (json.dumps(result), hid)
        )
    elif action == "approve":
        if (
            row["status"] != "pending"
            or not row["evaluation"]
            or row["evaluation"]["verdict"] not in ("supported", "validated")
        ):
            raise Problem(
                409, "Approval requires a pending version with a successful evaluation"
            )
        db.execute("UPDATE harnesses SET status='approved' WHERE id=?", (hid,))
    elif action == "revoke":
        db.execute("UPDATE harnesses SET status='revoked' WHERE id=?", (hid,))
        db.execute(
            "DELETE FROM harness_pins WHERE project=? AND harness=?", (project, hid)
        )
    elif action == "install":
        if row["status"] != "approved":
            raise Problem(409, "Approval required before installation")
        if row["installed"]:
            return row
        previous = db.execute(
            "SELECT harness FROM harness_pins WHERE project=? AND actor_id=? AND slug=?",
            (project, uid, row["slug"]),
        ).fetchone()
        if previous:
            _event(db, actor, previous[0], "uninstall")
        db.execute(
            "INSERT OR REPLACE INTO harness_pins VALUES(?,?,?,?)",
            (project, uid, row["slug"], hid),
        )
    else:
        if not row["installed"]:
            return row
        db.execute(
            "DELETE FROM harness_pins WHERE project=? AND actor_id=? AND harness=?",
            (project, uid, hid),
        )
    _event(db, actor, hid, action)
    return _get(db, actor, hid)


if __name__ == "__main__":
    print(json.dumps([_cpu_check(m) for m in json.load(sys.stdin)]))
