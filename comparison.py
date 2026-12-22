"""Run one fixed CPU recipe on two user-supplied samples, without an external provider."""

import copy
import tempfile
import time
from pathlib import Path

import campaign
from lab_access import Problem, authorized


def compare(path, data, authorization, shared):
    from server import create, transition, field

    with authorized(path, authorization, shared) as (_, actor):
        if actor["role"] != "lead":
            raise Problem(403, "Only leads can run inline comparisons")
    if not isinstance(data, dict) or set(data) != {"title", "baseline", "candidate"}:
        raise Problem(400, "Expected title and two samples")
    plan = copy.deepcopy(campaign.EXAMPLE)
    plan["title"] = field(data, "title", 300)
    plan["criteria"][0] = (
        "Report both sample means and their difference in input units."
    )
    for step in plan["steps"][:2]:
        step["values"] = data[step["id"]]
    try:
        spec = campaign.brief(plan)
    except (ValueError, OverflowError) as error:
        raise Problem(400, str(error)) from None
    updates = []
    # Do not hold SQLite's writer lock during resampling. Reauthorize before committing.
    with tempfile.TemporaryDirectory() as tmp:
        result = campaign.run(dict(spec, id=0), updates.append, 5, Path(tmp), "inline")
    with authorized(path, authorization, shared) as (db, actor):
        task_id = create(db, spec, time.time(), actor)["id"]

        def apply(action, **body):
            return transition(db, task_id, action, body, time.time(), actor)

        lease = apply("claim", worker="Built-in CPU", model="campaign")["lease"]
        for message in updates:
            apply("progress", lease=lease, message=message)
        return apply("submit", lease=lease, **result)
