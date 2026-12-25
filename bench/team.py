"""Validation-only adaptive search with a single metered budget per team.

The proposer must honor its token and time allowances (including child calls).
Both callbacks must enforce the passed timeout on their subprocesses. A provider
that reports token usage only after returning may overshoot its reservation.
The coordinator accounts for this usage but never selects an over-limit result.
"""

import copy
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


def run_team(
    propose,
    validate,
    *,
    tokens=100_000,
    seconds=1800,
    workers=2,
    log_path=None,
    stop_if=None,
):
    """Compare two independent experiments, then try a validation-led refinement.

    propose(role, feedback, token_limit, seconds_left) returns (candidate, usage).
    usage is a count or a mapping containing 'tokens'. None candidates represent
    metered failures. validate(candidate, seconds_left) returns (score, feedback).
    Use only the training split and validation windows inside both callbacks.
    Lower finite scores win. The final test set belongs to the separate judge.

    The optional exclusive JSONL ledger never records content or exception text.
    """
    if type(tokens) is not int or tokens < 3 or type(workers) is not int or workers < 1:
        raise ValueError("Require at least three tokens and one worker")
    if type(seconds) not in (float, int) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Require a finite positive time budget")
    start = time.monotonic()
    deadline = start + seconds
    log = Path(log_path) if log_path is not None else None
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.touch(mode=0o600, exist_ok=False)

    def event(stage, **data):
        if log:
            record = {"stage": stage, "elapsed": time.monotonic() - start, **data}
            with log.open("a", encoding="utf8") as out:
                out.write(json.dumps(record, allow_nan=False) + "\n")

    def experiment(role, limit, feedback):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout", 0, None, None, ""
        try:
            candidate, usage = propose(role, feedback, limit, remaining)
            count = usage["tokens"] if isinstance(usage, dict) else usage
            if type(count) is not int or count < 0:
                return "unmetered", None, None, None, ""
        except Exception:  # noqa: BLE001 - unknown charges cannot be spent again
            return "unmetered", None, None, None, ""
        if count > limit:
            return "over_reservation", count, None, None, ""
        if candidate is None:
            return "invalid", count, None, None, "No candidate was returned."
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout", count, None, None, ""
        try:
            score, feedback = validate(candidate, remaining)
            if type(score) not in (float, int) or not math.isfinite(score):
                score = None
            if not isinstance(feedback, str):
                feedback = ""
        except Exception:  # noqa: BLE001 - retain usage, never forward exception content
            return "invalid", count, None, None, "Validation failed."
        if time.monotonic() > deadline:
            return "timeout", count, None, None, ""
        return (
            ("ok" if score is not None else "invalid"),
            count,
            candidate,
            score,
            feedback,
        )

    roles = ("explore", "challenge", "refine")
    results = {}
    spent = 0
    unknown = False
    pool = ThreadPoolExecutor(max_workers=min(2, workers))
    try:
        initial = (roles[:2],) if workers > 1 else (roles[:1], roles[1:2])
        for batch in (*initial, roles[2:]):
            if unknown or spent >= tokens or time.monotonic() >= deadline:
                break
            refining = batch == roles[2:]
            limit = tokens - spent if refining else min(tokens // 3, tokens - spent)
            feedback = None
            if refining:
                feedback = [
                    {
                        "role": role,
                        "candidate": copy.deepcopy(results[role][2]),
                        "score": results[role][3],
                        "feedback": results[role][4],
                    }
                    for role in roles[:2]
                ]
                if stop_if and stop_if(copy.deepcopy(feedback)):
                    event("early_stop", spent=spent)
                    break
            # Reserve the full wave before starting any provider calls. Only
            # the coordinator reconciles actuals and reclaims unused tokens.
            event("reserve", roles=batch, limit_each=limit, spent=spent)
            pending = {
                pool.submit(experiment, role, limit, feedback): role for role in batch
            }
            try:
                for task in as_completed(
                    pending, timeout=max(0, deadline - time.monotonic())
                ):
                    role = pending[task]
                    results[role] = task.result()
                    status, cost, _, score, _ = results[role]
                    unknown |= cost is None
                    spent += cost or 0
                    event(
                        "complete", role=role, status=status, tokens=cost, score=score
                    )
            except TimeoutError:
                for task, role in pending.items():
                    if role not in results:
                        cost = 0 if task.cancel() else None
                        results[role] = ("timeout", cost, None, None, "")
                        unknown |= cost is None
                break
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    trials = [
        {
            "role": role,
            "status": results[role][0],
            "tokens": results[role][1],
            "score": results[role][3],
        }
        for role in roles
        if role in results
    ]
    eligible = [r for r in trials if r["status"] == "ok"]
    elapsed = time.monotonic() - start
    winner = None
    if elapsed >= seconds or any(r["status"] == "timeout" for r in trials):
        status = "timeout"
    elif unknown:
        status = "unmetered"
    elif spent > tokens:
        status = "token_limit"
    elif eligible:
        status = "ok"
        winner = min(eligible, key=lambda r: r["score"])
    else:
        status = "invalid"
    best_role = winner["role"] if winner else None
    summary = {
        "status": status,
        "tokens": None if unknown else spent,
        "seconds": elapsed,
        "score": winner["score"] if winner else None,
        "best_role": best_role,
        "trials": trials,
    }
    event("finish", **summary)
    return dict(summary, best=results[best_role][2] if winner else None)
