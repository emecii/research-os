"""UTC stage-start cohorts derived from the durable objective attempt history."""

from datetime import datetime

import objectives


def _empty():
    return dict(started=0, running=0, succeeded=0, failed=0, stopped=0, wall_seconds=0)


def daily_summary(db, actor, shared):
    # Use the coordinator's clock and reap before counting expired leases.
    now = objectives.time.time()
    day = objectives.iso(now)[:10]
    objectives.schema(db)
    objectives.reap(db, actor["project"], now, shared)
    groups = {}
    rows = db.execute(
        """SELECT json_extract(a.value, '$.harness'), json_extract(a.value, '$.outcome'),
                  json_extract(a.value, '$.started_at'), json_extract(a.value, '$.finished_at'),
                  json_extract(o.body, '$.timeout')
             FROM objectives o, json_each(o.body, '$.attempts') a
            WHERE o.project=? AND substr(json_extract(a.value, '$.started_at'),1,10)=?""",
        (actor["project"], day),
    )
    for harness, outcome, start, finish, timeout in rows:
        if harness not in groups:
            groups[harness] = _empty()
        counts = groups[harness]
        counts["started"] += 1
        counts["succeeded" if outcome == "submitted" else outcome] += 1
        # A disconnected worker may only be reaped much later. Never attribute
        # more than the assigned timeout. This is not billed or CPU time.
        end = datetime.fromisoformat(finish).timestamp() if finish else now
        elapsed = end - datetime.fromisoformat(start).timestamp()
        counts["wall_seconds"] += min(timeout, max(0, elapsed))
    totals = _empty()
    for counts in groups.values():
        counts["wall_seconds"] = int(counts["wall_seconds"])
        for field, value in counts.items():
            totals[field] += value
    return dict(day=day, **totals, by_harness=[
        dict(harness=name, **groups[name]) for name in sorted(groups)
    ])
