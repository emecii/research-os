"""Durable orchestration. All decisions below run inside one authorized write transaction."""

from datetime import datetime, timezone
import json
import re
import secrets
import time

from lab_access import Problem, digest

STAGES = {"planning": "plan", "executing": "execute", "verifying": "verify"}
LEASE_SECONDS = 30


def iso(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS objectives(
        id INTEGER PRIMARY KEY, project TEXT NOT NULL, body TEXT NOT NULL,
        state TEXT NOT NULL, request_key TEXT, UNIQUE(project, request_key))""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS objectives_queue ON objectives(project,state,id)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS dispatches(
        objective INTEGER PRIMARY KEY, project TEXT NOT NULL, worker INTEGER UNIQUE,
        owner INTEGER, secret BLOB, expires REAL, deadline REAL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS allocation(
        project TEXT PRIMARY KEY, daily_limit INTEGER, concurrency INTEGER, day TEXT, used INTEGER)""")


def lead(actor):
    if actor["role"] != "lead":
        raise Problem(403, "Lead access required")


def number(data, key, low, high, default=None):
    value = data.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise Problem(400, f"{key} must be an integer from {low} to {high}")
    return value


def log(row, message, now):
    row["events"].append({"at": iso(now), "message": message})


def save(db, row):
    db.execute(
        "UPDATE objectives SET body=?,state=? WHERE id=?",
        (json.dumps(row), row["status"], row["id"]),
    )


def load(db, project, oid):
    result = db.execute(
        "SELECT body FROM objectives WHERE project=? AND id=?", (project, oid)
    ).fetchone()
    if not result:
        raise Problem(404, "Unknown objective")
    return json.loads(result[0])


def create(db, actor, data, now):
    from server import field

    lead(actor)
    if data.keys() - {
        "objective",
        "context",
        "model",
        "max_steps",
        "budget",
        "timeout",
        "request_key",
        "verifier_model",
        "literature_query",
    }:
        raise Problem(400, "Unknown objective option")
    model = data.get("model", "cpu")
    if (
        not isinstance(model, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model)
        or model == "any"
    ):
        raise Problem(400, "Use cpu or an exact model identifier")
    verifier = data.get("verifier_model", model)
    if (
        not isinstance(verifier, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", verifier)
        or verifier == "any"
        or (model == "cpu") != (verifier == "cpu")
    ):
        raise Problem(
            400, "Choose two specific external models or use CPU for both roles"
        )
    query = data.get("literature_query", "")
    if (
        not isinstance(query, str)
        or len(query) > 300
        or (query and not query.isprintable())
    ):
        raise Problem(
            400, "Literature search requires at most 300 printable characters"
        )
    context = data.get("context", "")
    if not isinstance(context, str) or len(context) > 32000:
        raise Problem(400, "Context must be text up to 32,000 characters")
    budget = number(data, "budget", 3, 15, 8)
    steps = number(data, "max_steps", 1, 6, min(4, budget - 2))
    if budget < steps + 2:
        raise Problem(
            400, "Allow at least one call per step plus planning and verification"
        )
    row = dict(
        objective=field(data, "objective", 4000),
        context=context.strip(),
        literature_query=query.strip(),
        model=model,
        verifier_model=verifier,
        max_steps=steps,
        budget=budget,
        timeout=number(data, "timeout", 30 if query.strip() else 10, 300, 90),
        used=0,
        status="planning",
        steps=[],
        results=[],
        verification=None,
        events=[],
        active=None,
        reason="",
        created_at=iso(now),
        attempts=[],
        author=actor["name"],
    )
    project = actor["project"]
    key = field(data, "request_key", 128) if "request_key" in data else None
    if key:
        prior = db.execute(
            "SELECT body FROM objectives WHERE project=? AND request_key=?",
            (project, key),
        ).fetchone()
        if prior:
            saved = json.loads(prior[0])
            if any(
                saved.get(k, "") != row[k]
                for k in (
                    "objective",
                    "context",
                    "literature_query",
                    "verifier_model",
                    "model",
                    "budget",
                    "max_steps",
                    "timeout",
                )
            ):
                raise Problem(409, "Request key already used for a different objective")
            return saved
    row["id"] = db.execute(
        "INSERT INTO objectives(project,body,state,request_key) VALUES(?, '{}','planning',?)",
        (project, key),
    ).lastrowid
    log(row, actor["name"] + " posted the objective", now)
    save(db, row)
    return row


def allocation(db, actor, now, data=None):
    project = actor["project"]
    day = iso(now)[:10]
    db.execute("INSERT OR IGNORE INTO allocation VALUES(?,100,4,?,0)", (project, day))
    db.execute(
        "UPDATE allocation SET day=?,used=0 WHERE project=? AND day<?",
        (day, project, day),
    )
    if data is not None:
        lead(actor)
        if set(data) != {"daily_limit", "concurrency"}:
            raise Problem(400, "Expected daily_limit and concurrency")
        db.execute(
            "UPDATE allocation SET daily_limit=?,concurrency=? WHERE project=?",
            (
                number(data, "daily_limit", 1, 10000),
                number(data, "concurrency", 1, 32),
                project,
            ),
        )
    limit, concurrency, day, used = db.execute(
        "SELECT daily_limit,concurrency,day,used FROM allocation WHERE project=?",
        (project,),
    ).fetchone()
    running = db.execute(
        "SELECT count(*) FROM dispatches WHERE project=?", (project,)
    ).fetchone()[0]
    return dict(
        daily_limit=limit, concurrency=concurrency, day=day, used=used, running=running
    )


def end_attempt(db, row, now, outcome):
    db.execute("DELETE FROM dispatches WHERE objective=?", (row["id"],))
    row["attempts"][-1].update(outcome=outcome, finished_at=iso(now))
    row["active"] = None


def failed(db, row, now, reason):
    end_attempt(db, row, now, "failed")
    log(row, reason, now)
    # Always leave room for the rest of the plan, including a verifier.
    needed = {
        "planning": 3,
        "executing": len(row["steps"]) - len(row["results"]) + 1,
        "verifying": 1,
    }
    if row["budget"] - row["used"] < needed[row["status"]]:
        row.update(
            status="blocked",
            reason="Insufficient calls left to finish and verify. " + reason,
        )
    save(db, row)


def reap(db, project, now, shared):
    for oid, owner, expires in db.execute(
        "SELECT objective,owner,expires FROM dispatches WHERE project=?", (project,)
    ).fetchall():
        if expires <= now:
            reason = "Worker lease expired"
        elif (
            shared
            and not db.execute(
                "SELECT 1 FROM credentials WHERE id=? AND revoked IS NULL AND expires>?",
                (owner, now),
            ).fetchone()
        ):
            reason = "Worker credential disabled"
        else:
            continue
        failed(db, load(db, project, oid), now, reason)


def independent(row, worker):
    return all(
        a["worker_id"] != worker["id"]
        and (not worker["actor_id"] or a["actor_id"] != worker["actor_id"])
        for a in row["attempts"]
        if a["stage"] != "verify"
    )


def poll(db, actor, worker, now):
    import fleet

    project = actor["project"]
    limits = allocation(db, actor, now)
    if (
        limits["used"] >= limits["daily_limit"]
        or limits["running"] >= limits["concurrency"]
        or db.execute(
            "SELECT 1 FROM dispatches WHERE worker=?", (worker["id"],)
        ).fetchone()
    ):
        return {"job": None}
    todo = db.execute(
        """SELECT body FROM objectives WHERE project=? AND state IN ('planning','executing','verifying')
                       AND id NOT IN (SELECT objective FROM dispatches)
                       ORDER BY CASE state WHEN 'verifying' THEN 0 WHEN 'executing' THEN 1 ELSE 2 END,id""",
        (project,),
    )
    for (body,) in todo:
        row = json.loads(body)
        stage = STAGES[row["status"]]
        target = (
            row.get("verifier_model", row["model"])
            if stage == "verify"
            else row["model"]
        )
        if (
            not fleet.matches(worker, stage, target)
            or (row.get("literature_query") and not worker.get("literature"))
            or stage == "verify"
            and not independent(row, worker)
        ):
            continue
        if row["used"] >= row["budget"]:
            continue
        if (
            stage == "execute"
            and worker["stages"]
            and "verify" in worker["stages"]
            and independent(row, worker)
        ):
            # Avoid spending the last independent verifier on execution when an author can execute.
            available = fleet.list_workers(db, actor, now)
            if any(
                w["status"] == "online"
                and fleet.matches(w, stage, row["model"])
                and (not row.get("literature_query") or w.get("literature"))
                and any(a["worker_id"] == w["id"] for a in row["attempts"])
                for w in available
            ):
                continue
        key = secrets.token_urlsafe(32)
        deadline = now + row["timeout"]
        db.execute(
            "INSERT INTO dispatches VALUES(?,?,?,?,?,?,?)",
            (
                row["id"],
                project,
                worker["id"],
                actor["id"],
                digest(key),
                min(deadline, now + LEASE_SECONDS),
                deadline,
            ),
        )
        db.execute("UPDATE allocation SET used=used+1 WHERE project=?", (project,))
        row["used"] += 1
        row["active"] = dict(name=worker["name"], stage=stage, worker_id=worker["id"])
        row["attempts"].append(
            dict(
                **row["active"],
                actor_id=actor["id"],
                harness=worker["harness"],
                model=worker["model"],
                index=len(row["results"]),
                started_at=iso(now),
                outcome="running",
            )
        )
        log(
            row,
            f"{worker['name']} started {stage} · call {row['used']} of {row['budget']}",
            now,
        )
        save(db, row)
        job = {
            k: row[k]
            for k in (
                "objective",
                "context",
                "steps",
                "results",
                "timeout",
                "model",
                "max_steps",
            )
        }
        job["model"] = target
        job["literature_query"] = row.get("literature_query", "")
        job["max_steps"] = row.get("plan_limit", row["max_steps"])
        if stage == "plan":
            job["max_steps"] = min(row["max_steps"], row["budget"] - row["used"] - 1)
        job.update(
            objective_id=row["id"], index=len(row["results"]), lease=key, stage=stage
        )
        return {"job": job}
    return {"job": None}


def finish(db, actor, worker, action, data, now):
    from reasoning import validate

    key = data.get("lease")
    entry = db.execute(
        "SELECT objective,secret,deadline FROM dispatches WHERE worker=? AND owner=? AND project=?",
        (worker["id"], actor["id"], actor["project"]),
    ).fetchone()
    if (
        not entry
        or not isinstance(key, str)
        or not secrets.compare_digest(entry[1], digest(key))
    ):
        if action == "heartbeat":
            return {"active": False}
        raise Problem(409, "Lease expired or inactive")
    oid, _, deadline = entry
    if action == "heartbeat":
        db.execute(
            "UPDATE dispatches SET expires=? WHERE objective=?",
            (min(now + LEASE_SECONDS, deadline), oid),
        )
        return {"active": True}
    row = load(db, actor["project"], oid)
    stage = STAGES[row["status"]]
    if action == "fail":
        failed(db, row, now, f"{worker['name']} failed during {stage}")
        return {"ok": True}
    try:
        maximum = (
            min(row["max_steps"], row["budget"] - row["used"] - 1)
            if stage == "plan"
            else row["max_steps"]
        )
        output = validate(stage, data.get("output"), maximum)
    except (ValueError, TypeError, KeyError) as exc:
        raise Problem(400, "Invalid stage output") from exc
    end_attempt(db, row, now, "submitted")
    if stage == "plan":
        row.update(steps=output["steps"], status="executing", plan_limit=maximum)
        message = f"Planned {len(row['steps'])} steps"
    elif stage == "execute":
        row["results"].append(output)
        message = f"Returned evidence for step {len(row['results'])}"
        if len(row["results"]) == len(row["steps"]):
            row["status"] = "verifying"
    else:
        row.update(verification=output, status="completed")
        message = "Independent assessment: " + output["verdict"]
    log(row, worker["name"] + " · " + message, now)
    save(db, row)
    return {"ok": True}


def dispatch(db, actor, route, data, shared):
    import fleet

    schema(db)
    now = time.time()
    project = actor["project"]
    reap(db, project, now, shared)
    if route == "/api/budget":
        return allocation(db, actor, now, data)
    if route == "/api/objectives":
        if data is not None:
            return create(db, actor, data, now)
        return [
            json.loads(r[0])
            for r in db.execute(
                "SELECT body FROM objectives WHERE project=? ORDER BY id DESC",
                (project,),
            )
        ]
    match = re.fullmatch(r"/api/objectives/([0-9]{1,18})/cancel", route)
    if match and data is not None:
        lead(actor)
        row = load(db, project, int(match[1]))
        if row["status"] not in STAGES:
            raise Problem(409, "Objective already closed")
        if row["active"]:
            end_attempt(db, row, now, "stopped")
        row.update(status="stopped", reason="Stopped by " + actor["name"])
        log(row, row["reason"], now)
        save(db, row)
        return row
    if route == "/api/workers" and data is None:
        workers = fleet.list_workers(db, actor, now)
        busy = {
            w[0]: w[1]
            for w in db.execute(
                "SELECT worker,objective FROM dispatches WHERE project=?", (project,)
            )
        }
        for worker in workers:
            if worker["id"] in busy:
                worker.update(status="busy", objective_id=busy[worker["id"]])
        return workers
    if data is not None and route == "/api/workers/register":
        return fleet.register(db, actor, data, now)
    if data is not None and route in {
        "/api/workers/" + s for s in ("poll", "submit", "fail", "heartbeat")
    }:
        worker = fleet.identify(db, actor, data, now)
        action = route.split("/")[-1]
        if action == "poll":
            return poll(db, actor, worker, now)
        return finish(db, actor, worker, action, data, now)
    raise Problem(404, "Unknown route")
