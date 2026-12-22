"""Project-scoped materialized provenance. Caller owns the authorized SQLite transaction."""

import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from lab_access import Problem

RELATIONS = (
    "supports",
    "contradicts",
    "extends",
    "replicates",
    "depends_on",
    "supersedes",
    "related_to",
)
DOI = re.compile(r"(?i)(?<![a-z0-9])10\.[0-9]{4,9}/[a-z0-9._;()/:+-]{1,205}")


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS knowledge_nodes (
        project TEXT, id TEXT, payload TEXT NOT NULL, PRIMARY KEY(project,id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS knowledge_edges (
        project TEXT, id TEXT, source TEXT NOT NULL, target TEXT NOT NULL,
        kind TEXT NOT NULL, payload TEXT NOT NULL, owner INTEGER,
        retraction TEXT, PRIMARY KEY(project,id))""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS knowledge_annotations
        ON knowledge_edges(project,source,target,kind)
        WHERE owner IS NOT NULL AND retraction IS NULL""")
    db.execute("""CREATE TABLE IF NOT EXISTS knowledge_dirty (
        project TEXT, kind TEXT, source_id INTEGER, PRIMARY KEY(project,kind,source_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS knowledge_backfill (
        project TEXT, kind TEXT, PRIMARY KEY(project,kind))""")


def sync(db, project):
    """Backfill each source table once per project, then index only changed rows."""
    _schema(db)
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    for table, field, derive in (
        ("tasks", "payload", _task),
        ("objectives", "body", _objective),
    ):
        if table not in tables:
            continue
        # These identifiers are constants. Both changes and index updates share
        # SQLite's transaction boundaries, so a rolled-back mutation cannot leak.
        for op in ("INSERT", "UPDATE OF " + field):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS knowledge_{table}_{op.split()[0]}
                AFTER {op} ON {table} BEGIN
                    INSERT OR IGNORE INTO knowledge_dirty VALUES (NEW.project,'{table}',NEW.id);
                END""")
        if db.execute(
            "INSERT OR IGNORE INTO knowledge_backfill VALUES (?,?)", (project, table)
        ).rowcount:
            db.execute(
                f"""INSERT OR IGNORE INTO knowledge_dirty
                           SELECT project,?,id FROM {table} WHERE project=?""",
                (table, project),
            )
        changed = db.execute(
            f"""SELECT t.{field} FROM knowledge_dirty d
            JOIN {table} t ON t.id=d.source_id AND t.project=d.project
            WHERE d.project=? AND d.kind=? ORDER BY t.id""",
            (project, table),
        )
        graph = Projection(db, project)
        for (raw,) in changed:
            derive(graph, json.loads(raw))
        db.execute(
            "DELETE FROM knowledge_dirty WHERE project=? AND kind=?", (project, table)
        )
    if "evidence" in tables:
        # Evidence rows are append-only. Never pull file content into the index.
        rows = db.execute(
            """SELECT e.id,e.task,e.name,e.size,e.sha256,e.at,e.author
               FROM evidence e JOIN tasks t ON t.id=e.task
               WHERE t.project=? AND NOT EXISTS (
                   SELECT 1 FROM knowledge_nodes n WHERE n.project=t.project AND n.id='file:'||e.id)
               ORDER BY e.id""",
            (project,),
        )
        graph = Projection(db, project)
        for fid, tid, name, size, sha, at, author in rows:
            key = graph.node(
                f"file:{fid}",
                "artifact",
                name,
                f"{size} bytes · SHA-256 {sha}",
                "attached",
                author,
                at,
                task_id=tid,
                file_id=fid,
                sha256=sha,
                size=size,
            )
            graph.link(
                f"task:{tid}",
                key,
                "has_attachment",
                author,
                at,
                "File attached to this task.",
            )


class Projection:
    def __init__(self, db, project):
        self.db, self.project = db, project

    def node(self, key, kind, title, body, status, author, at, **metadata):
        payload = dict(
            id=key,
            kind=kind,
            title=title,
            body=body,
            status=status,
            author=author,
            at=at,
            **metadata,
        )
        self.db.execute(
            """INSERT INTO knowledge_nodes VALUES(?,?,?)
            ON CONFLICT(project,id) DO UPDATE SET payload=excluded.payload
            WHERE knowledge_nodes.payload<>excluded.payload""",
            (self.project, key, json.dumps(payload)),
        )
        return key

    def link(self, source, target, kind, author, at, note):
        key = (
            "auto:"
            + hashlib.sha256(json.dumps([source, target, kind]).encode()).hexdigest()
        )
        edge = {
            "id": key,
            "source": source,
            "target": target,
            "kind": kind,
            "note": note,
            "author": author,
            "at": at,
            "manual": False,
        }
        self.db.execute(
            """INSERT OR IGNORE INTO knowledge_edges
            (project,id,source,target,kind,payload) VALUES(?,?,?,?,?,?)""",
            (self.project, key, source, target, kind, json.dumps(edge)),
        )

    def papers(self, source, text, author, at):
        seen = set()
        for m in DOI.finditer(text):
            doi = m[0].lower().rstrip(".,;:")
            if doi.count(")") > doi.count("("):
                doi = doi.rstrip(")")
            if doi.endswith("/") or doi in seen:
                continue
            seen.add(doi)
            url = "https://doi.org/" + doi
            key = self.node(
                "paper:" + doi,
                "paper",
                doi,
                url,
                "cited",
                "Reference",
                "",
                url=url,
                doi=doi,
            )
            self.link(
                source,
                key,
                "cites",
                author,
                at,
                "DOI mentioned in the source. Citation alone does not validate a claim.",
            )
            if len(seen) >= 50:
                break


def _objective(g, row):
    oid = row["id"]
    author, at = row["author"], row["created_at"]
    key = g.node(
        f"objective:{oid}",
        "objective",
        row["objective"],
        row.get("context", ""),
        row["status"],
        author,
        at,
        objective_id=oid,
        model=row["model"],
    )
    g.papers(key, row["objective"] + "\n" + row.get("context", ""), author, at)
    if harness := row.get("harness"):
        hid = harness["id"]
        version = harness["version"]
        node = g.node(
            f"harness:{hid}",
            "harness",
            f"{harness['title']} · {version}",
            f"{harness['slug']} · SHA-256 {harness['digest']}",
            "recorded",
            "Harness Store",
            "",
            harness_id=hid,
            digest=harness["digest"],
            version=version,
        )
        g.link(
            key,
            node,
            "uses_harness",
            author,
            at,
            "Version pinned when the objective was posted.",
        )
    for ref in row.get("knowledge_sources", []):
        # A snapshot was authorized when the lead posted the objective.
        if g.db.execute(
            "SELECT 1 FROM knowledge_nodes WHERE project=? AND id=?",
            (g.project, ref["id"]),
        ).fetchone():
            g.link(
                key,
                ref["id"],
                "uses_context",
                author,
                at,
                "Selected as prior context with status " + ref["status"] + ".",
            )
    attempts = {
        (a["stage"], a["index"]): a
        for a in row["attempts"]
        if a["outcome"] == "submitted"
    }
    plan = attempts.get(("plan", 0), {})
    findings = []
    evidence = row.get("step_results", row["results"])
    for i, step in enumerate(row["steps"]):
        n = i + 1
        run = attempts.get(("execute", i), {})
        step_key = g.node(
            f"{key}:step:{n}",
            "step",
            step["title"],
            step["instruction"],
            "completed"
            if i < len(evidence) and evidence[i] is not None
            else ("stopped" if row["status"] == "stopped" else "planned"),
            plan.get("name", author),
            plan.get("finished_at", at),
            objective_id=oid,
            step=n,
        )
        g.link(
            key,
            step_key,
            "has_step",
            plan.get("name", author),
            plan.get("finished_at", at),
            f"Plan step {n}.",
        )
        if row.get("dependencies"):
            for parent in row["dependencies"][i]:
                g.link(step_key, f"{key}:step:{parent + 1}", "depends_on",
                       plan.get("name", author), plan.get("finished_at", at),
                       f"Requires evidence from step {parent + 1}.")
        if i >= len(evidence) or evidence[i] is None:
            continue
        result = evidence[i]
        who, when = run.get("name", author), run.get("finished_at", at)
        summary = result["summary"]
        body = summary + "\n\n" + result["evidence"]
        finding = g.node(
            f"{key}:finding:{n}",
            "finding",
            summary[:160],
            body,
            "unverified",
            who,
            when,
            objective_id=oid,
            step=n,
            model=run.get("model", row["model"]),
            worker_id=run.get("worker_id"),
        )
        findings.append(finding)
        g.link(
            step_key, finding, "produced", who, when, "Worker submission for this step."
        )
        g.papers(finding, body, who, when)
    if review := row.get("verification"):
        run = attempts.get(("verify", len(findings)), {})
        who, when = run.get("name", "Verifier"), run.get("finished_at", at)
        body = review["summary"] + "\n\n" + review["evidence"]
        decision = g.node(
            f"{key}:verification",
            "verification",
            review["summary"][:160],
            body,
            review["verdict"],
            who,
            when,
            objective_id=oid,
            model=run.get("model", row.get("verifier_model", row["model"])),
            worker_id=run.get("worker_id"),
        )
        g.link(
            decision,
            key,
            "assesses",
            who,
            when,
            "Objective-level verdict: " + review["verdict"] + ".",
        )
        for finding in findings:
            g.link(
                decision,
                finding,
                "reviews",
                who,
                when,
                "Reviewed as part of the full objective.",
            )
        g.papers(decision, body, who, when)


def _task(g, row):
    tid = row["id"]
    first = row["events"][0]
    author, at = first.get("actor", "Researcher"), first["at"]
    body = row["description"] + "\n\nSuccess criteria\n" + "\n".join(row["criteria"])
    key = g.node(
        f"task:{tid}",
        "task",
        row["title"],
        body,
        row["status"],
        author,
        at,
        task_id=tid,
    )
    g.papers(key, body, author, at)
    entries = row.get("submissions", [])
    for n, sub in enumerate(entries, 1):
        who, when = sub.get("actor") or sub["worker"], sub["at"]
        status = "superseded"
        if n == len(entries) and row["status"] in ("accepted", "review", "cancelled"):
            status = row["status"]
        text = sub["findings"]
        finding = g.node(
            f"{key}:submission:{n}",
            "finding",
            f"{row['title']} · Submission {n}",
            text,
            status,
            who,
            when,
            task_id=tid,
            submission=n,
            worker=sub["worker"],
            model=sub["model"],
        )
        g.link(key, finding, "received", who, when, "Submitted for review.")
        if n > 1:
            g.link(
                finding,
                f"{key}:submission:{n - 1}",
                "supersedes",
                who,
                when,
                "Later submission on the same task.",
            )
        g.papers(finding, text, who, when)
        for j, url in enumerate(sub.get("artifacts", []), 1):
            artifact = g.node(
                f"{finding}:url:{j}",
                "artifact",
                f"External reference {j}",
                url,
                "linked",
                who,
                when,
                url=url,
                task_id=tid,
            )
            g.link(
                finding,
                artifact,
                "references",
                who,
                when,
                "Submitted external link. Contents not checked.",
            )
            g.papers(artifact, url, who, when)


def _field(data, key, limit):
    v = data.get(key)
    if not isinstance(v, str) or not v.strip() or len(v) > limit or "\x00" in v:
        raise Problem(400, f"{key} must contain 1–{limit} characters")
    return v.strip()


def _get(db, project, key):
    raw = db.execute(
        "SELECT payload FROM knowledge_nodes WHERE project=? AND id=?", (project, key)
    ).fetchone()
    if not raw:
        raise Problem(404, "Unknown knowledge node")
    return json.loads(raw[0])


def snapshots(db, actor, ids):
    """Return project-authorized evidence snapshots, preserving caller order."""
    if (
        not isinstance(ids, list)
        or len(ids) > 8
        or any(type(k) is not str or len(k) > 256 for k in ids)
        or len(set(ids)) != len(ids)
    ):
        raise Problem(400, "Select up to eight distinct knowledge nodes")
    if not ids:
        return []
    sync(db, actor["project"])
    return [
        {k: node[k] for k in ("id", "title", "body", "kind", "status")}
        for node in (_get(db, actor["project"], key) for key in ids)
    ]


def _edge(raw, owner, actor):
    return dict(
        json.loads(raw),
        can_retract=owner is not None
        and (actor["id"] == owner or actor["role"] == "lead")
        and actor["role"] != "worker",
    )


def dispatch(db, actor, route, data):
    project = actor["project"]
    sync(db, project)
    if route == "/api/knowledge" and data is None:
        nodes = [
            json.loads(payload)
            for (payload,) in db.execute(
                "SELECT payload FROM knowledge_nodes WHERE project=? ORDER BY id",
                (project,),
            )
        ]
        edges = [
            _edge(raw, owner, actor)
            for raw, owner in db.execute(
                "SELECT payload,owner FROM knowledge_edges WHERE project=? AND retraction IS NULL ORDER BY id",
                (project,),
            )
        ]
        return {"nodes": nodes, "edges": edges}
    if route == "/api/knowledge/retractions" and data is None:
        return {
            "retractions": [
                {"link": json.loads(raw), "retraction": json.loads(audit)}
                for raw, audit in db.execute(
                    "SELECT payload,retraction FROM knowledge_edges WHERE project=? AND retraction IS NOT NULL ORDER BY id",
                    (project,),
                )
            ]
        }
    if data is None:
        raise Problem(404, "Unknown knowledge route")
    if route == "/api/knowledge/search":
        query = _field(data, "query", 256).casefold()
        limit = data.get("limit", 30)
        if (
            set(data) - {"query", "limit"}
            or type(limit) is not int
            or not 1 <= limit <= 100
        ):
            raise Problem(400, "Expected query and optional result limit from 1 to 100")
        hits = []
        for (raw,) in db.execute(
            "SELECT payload FROM knowledge_nodes WHERE project=? ORDER BY id",
            (project,),
        ):
            row = json.loads(raw)
            if any(
                query in row[k].casefold()
                for k in ("id", "kind", "title", "body", "status", "author")
            ):
                hits.append(row)
                if len(hits) == limit:
                    break
        return {"nodes": hits}
    if actor["role"] not in ("lead", "researcher"):
        raise Problem(403, "Researcher access required")
    now = datetime.now(timezone.utc).isoformat()
    if route == "/api/knowledge/claims" and set(data) == {"title", "body"}:
        key = "claim:" + uuid4().hex
        g = Projection(db, project)
        claim = _field(data, "title", 240)
        body = _field(data, "body", 16000)
        g.node(
            key,
            "claim",
            claim,
            body,
            "asserted",
            actor["name"],
            now,
            actor_id=actor["id"],
        )
        g.papers(key, claim + "\n" + body, actor["name"], now)
        return _get(db, project, key)
    if route == "/api/knowledge/links" and set(data) == {
        "source",
        "target",
        "kind",
        "note",
    }:
        a, b = _field(data, "source", 256), _field(data, "target", 256)
        kind = _field(data, "kind", 32)
        if kind not in RELATIONS or a == b:
            raise Problem(400, "Choose a supported relation and two distinct nodes")
        _get(db, project, a)
        _get(db, project, b)
        key = uuid4().hex
        row = {
            "id": key,
            "source": a,
            "target": b,
            "kind": kind,
            "note": _field(data, "note", 4096),
            "manual": True,
            "author": actor["name"],
            "actor_id": actor["id"],
            "at": now,
        }
        raw = json.dumps(row)
        if not db.execute(
            """INSERT OR IGNORE INTO knowledge_edges
            (project,id,source,target,kind,payload,owner) VALUES(?,?,?,?,?,?,?)""",
            (project, key, a, b, kind, raw, actor["id"]),
        ).rowcount:
            raise Problem(409, "This active relationship already exists")
        return _edge(raw, actor["id"], actor)
    match = re.fullmatch(r"/api/knowledge/links/([a-f0-9]{32})/retract", route)
    if match and set(data) == {"note"}:
        entry = db.execute(
            "SELECT owner FROM knowledge_edges WHERE project=? AND id=? AND retraction IS NULL",
            (project, match[1]),
        ).fetchone()
        if not entry:
            raise Problem(404, "Unknown active annotation")
        if actor["role"] != "lead" and entry[0] != actor["id"]:
            raise Problem(403, "Only the author or a lead may retract this link")
        audit = {
            "author": actor["name"],
            "actor_id": actor["id"],
            "at": now,
            "note": _field(data, "note", 4096),
        }
        db.execute(
            "UPDATE knowledge_edges SET retraction=? WHERE project=? AND id=?",
            (json.dumps(audit), project, match[1]),
        )
        return {"ok": True}
    raise Problem(400, "Unknown knowledge operation or unexpected fields")
