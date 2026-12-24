"""Lab problem board. The caller holds the same write transaction used to authenticate."""
import json
from uuid import uuid4

from delegations import _array, _digest, _url, _uuid
from lab_access import Problem
from sessions import _member, _stamp, _text

ROOT = "/api/problems"
FIELDS = {
    "post": {"id", "title", "description", "criteria", "reviewers", "requireReproduction"},
    "submit": {"id", "revision", "method", "approach", "findings", "evidence", "artifacts", "aiTool"},
    "review": {"revision", "checks", "comment", "reproduction", "reproductionEvidence", "conflictFree"},
    "challenge": {"revision", "comment"},
    "resolve": {"revision", "challengeId", "comment", "uphold"},
    "accept": {"revision", "comment"},
}


def _validate(action, data):
    if not isinstance(data, dict) or data.keys() - FIELDS[action]:
        raise Problem(400, "Unexpected fields for this action")


def _post(actor, data):
    if actor["role"] != "lead":
        raise Problem(403, "Only a lab lead can post a problem")
    _validate("post", data)
    criteria = [_text(item, "criterion", 2048).strip() for item in _array(data.get("criteria"), 1)]
    if len(set(item.casefold() for item in criteria)) != len(criteria):
        raise Problem(400, "Each criterion must be distinct")
    reviewers = data.get("reviewers", 1)
    reproduce = data.get("requireReproduction", False)
    if type(reviewers) is not int or not 1 <= reviewers <= 3 or type(reproduce) is not bool:
        raise Problem(400, "Choose 1 to 3 reviewers and whether reproduction is required")
    return dict(id=_uuid(data.get("id")), title=_text(data.get("title"), "title", 300),
                description=_text(data.get("description"), "description", 16000),
                criteria=criteria, reviewers=reviewers, requireReproduction=reproduce,
                creator=actor["id"], creatorName=actor["name"], createdAt=_stamp(), solutions=[])


def _revision(solution, data):
    if type(data.get("revision")) is not int or data["revision"] != solution["revision"]:
        raise Problem(409, "Refresh and check the latest solution revision")


def _artifact(value):
    if not _url(value).lower().startswith("https://"):
        raise Problem(400, "Use HTTPS artifact links")
    return value


def _submit(problem, actor, data):
    _validate("submit", data)
    member = actor["id"]
    solutions = problem["solutions"]
    # An evaluator remains conflicted even if the reviewed version was superseded.
    if member == problem["creator"] or any(
        review["reviewer"] == member for s in solutions for v in [s, *s["history"]]
        for review in v["reviews"]
    ):
        raise Problem(403, "Problem creators and reviewers cannot compete on this problem")
    key = _uuid(data.get("id"))
    old = next((s for s in solutions if s["id"] == key), None)
    history = []
    if old:
        if old["author"] != member:
            raise Problem(403, "Only the author can revise this solution")
        _revision(old, data)
        if old["acceptance"]:
            raise Problem(409, "An accepted revision is locked")
        history = old["history"] + [{k: v for k, v in old.items() if k != "history"}]
    elif "revision" in data or any(s["author"] == member for s in solutions):
        raise Problem(409, "Revise your existing solution using its ID and revision")

    method = data.get("method")
    if method not in ("human", "assisted", "agent"):
        raise Problem(400, "Specify how the solution was produced")
    tool = _text(data.get("aiTool", ""), "AI tool", 180, blank=method == "human").strip()
    if method == "human" and tool:
        raise Problem(400, "Choose an AI-assisted method to disclose a tool")
    payload = dict(id=key, author=member, authorName=actor["name"], method=method,
                   aiTool=tool, revision=len(history) + 1, submittedAt=_stamp(),
                   approach=_text(data.get("approach"), "approach", 16000),
                   findings=_text(data.get("findings"), "findings", 64000),
                   evidence=_text(data.get("evidence"), "evidence", 64000),
                   artifacts=[_artifact(a) for a in _array(data.get("artifacts", []))])
    solution = dict(payload, sha256=_digest({"problem": problem["id"], **payload}),
                    status="review", reviews=[], challenges=[], acceptance=None, history=history)
    if old:
        solutions[solutions.index(old)] = solution
    else:
        solutions.append(solution)


def _status(problem, solution):
    if any(not c["resolution"] for c in solution["challenges"]):
        return "challenged"
    if any(c["resolution"]["uphold"] for c in solution["challenges"]):
        return "changes"
    reviews = solution["reviews"]
    if any(not all(r["checks"]) or r["reproduction"] == "failed" for r in reviews):
        return "changes"
    if len(reviews) < problem["reviewers"] or (
        problem["requireReproduction"] and not any(r["reproduction"] == "passed" for r in reviews)
    ):
        return "review"
    return "accepted" if solution["acceptance"] else "ready"


def _review(problem, solution, actor, data, record):
    member = actor["id"]
    if member == problem["creator"] or any(s["author"] == member for s in problem["solutions"]):
        raise Problem(403, "Independent review requires a noncompeting lab member")
    if solution["acceptance"] or any(r["reviewer"] == member for r in solution["reviews"]):
        raise Problem(409, "This revision is already accepted or reviewed by you")
    if data.get("conflictFree") is not True:
        raise Problem(400, "Confirm that you have no conflict of interest")
    checks = data.get("checks")
    if (not isinstance(checks, list) or len(checks) != len(problem["criteria"])
            or not all(type(item) is bool for item in checks)):
        raise Problem(400, "Record a pass or fail for every criterion")
    reproduction = data.get("reproduction", "none")
    if reproduction not in ("none", "passed", "failed"):
        raise Problem(400, "Invalid reproduction outcome")
    evidence = _text(data.get("reproductionEvidence", ""), "reproduction evidence",
                     16000, blank=reproduction == "none")
    solution["reviews"].append(dict(record, reviewer=member, checks=checks, conflictFree=True,
                                    reproduction=reproduction, reproductionEvidence=evidence))


def _action(problem, solution, actor, action, data):
    _validate(action, data)
    _revision(solution, data)
    member = actor["id"]
    if action in ("resolve", "accept") and (actor["role"] != "lead" or member != problem["creator"]):
        raise Problem(403, "Only the posting lead may decide")
    record = dict(name=actor["name"], at=_stamp(),
                  comment=_text(data.get("comment", ""), "comment", 4096, blank=action == "accept"))
    if action == "review":
        _review(problem, solution, actor, data, record)
    elif action == "challenge":
        if member in (problem["creator"], solution["author"]):
            raise Problem(403, "A different lab member must challenge this solution")
        if any(c["author"] == member and not c["resolution"] for c in solution["challenges"]):
            raise Problem(409, "You already have an open challenge")
        solution["challenges"].append(dict(record, id=str(uuid4()), author=member, resolution=None))
    elif action == "resolve":
        key = _uuid(data.get("challengeId"))
        challenge = next((c for c in solution["challenges"] if c["id"] == key), None)
        if not challenge:
            raise Problem(404, "Challenge not found")
        if challenge["resolution"]:
            raise Problem(409, "Challenge already resolved")
        uphold = data.get("uphold", False)
        if type(uphold) is not bool:
            raise Problem(400, "Choose whether to uphold the challenge")
        challenge["resolution"] = dict(record, lead=member, uphold=uphold)
        if uphold and solution["acceptance"]:
            challenge["resolution"]["revokedAcceptance"] = solution["acceptance"]
            solution["acceptance"] = None
    elif action == "accept":
        if _status(problem, solution) != "ready":
            raise Problem(409, "Resolve challenges and pass all required independent checks first")
        solution["acceptance"] = dict(record, lead=member, sha256=solution["sha256"])
    solution["status"] = _status(problem, solution)


def dispatch(db, actor, route, data):
    _member(actor)
    if not actor["id"]:
        raise Problem(403, "Use a personal lab credential")
    project = actor["project"]
    db.execute("""CREATE TABLE IF NOT EXISTS studio_problems (
        project TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(project,id))""")
    if route == ROOT:
        if data is None:
            rows = db.execute("SELECT payload FROM studio_problems WHERE project=? ORDER BY rowid DESC",
                              (project,))
            return dict(me={k: actor[k] for k in ("id", "name", "role")},
                        problems=[json.loads(row[0]) for row in rows])
        problem = _post(actor, data)
        if not db.execute("INSERT OR IGNORE INTO studio_problems VALUES (?,?,?)",
                          (project, problem["id"], json.dumps(problem))).rowcount:
            raise Problem(409, "This problem ID is already in use")
        return problem
    parts = route.split("/")
    key = _uuid(parts[3])
    row = db.execute("SELECT payload FROM studio_problems WHERE project=? AND id=?",
                     (project, key)).fetchone()
    if not row:
        raise Problem(404, "Problem not found")
    problem = json.loads(row[0])
    if len(parts) == 4 and data is None:
        return problem
    if len(parts) == 5 and parts[4] == "submit" and data is not None:
        _submit(problem, actor, data)
    elif len(parts) == 6 and parts[5] in ("review", "challenge", "resolve", "accept") and data is not None:
        sid = _uuid(parts[4])
        solution = next((s for s in problem["solutions"] if s["id"] == sid), None)
        if not solution:
            raise Problem(404, "Solution not found")
        _action(problem, solution, actor, parts[5], data)
    else:
        raise Problem(404, "Unknown problem route")
    db.execute("UPDATE studio_problems SET payload=? WHERE project=? AND id=?",
               (json.dumps(problem, ensure_ascii=False), project, key))
    return problem
