"""Declarative, deterministic CPU campaigns. No task-supplied code or network calls."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import sys
import tempfile
import time

from worker import api, board_url

MAX_STEPS, MAX_OBSERVATIONS, RESAMPLES = 8, 256, 1000
EXAMPLE = {
    "title": "Does the lower mean latency survive an outlier check?",
    "criteria": [
        "Report both sample means and their difference in milliseconds.",
        "Estimate uncertainty with an independent-sample bootstrap.",
        "Repeat without each sample's maximum and flag a change of direction.",
    ],
    "steps": [
        {"id": "baseline", "op": "sample", "values": [15, 16, 15, 15, 17, 16, 15, 16]},
        {"id": "candidate", "op": "sample", "values": [11, 13, 12, 10, 11, 12, 13, 52]},
        {"id": "effect", "op": "difference", "inputs": ["candidate", "baseline"]},
        {"id": "base_clean", "op": "omit_max", "inputs": ["baseline"]},
        {"id": "trial_clean", "op": "omit_max", "inputs": ["candidate"]},
        {"id": "trimmed", "op": "difference", "inputs": ["trial_clean", "base_clean"]},
        {"id": "robustness", "op": "sensitivity", "inputs": ["effect", "trimmed"]},
    ],
}


def validate(steps):
    if type(steps) is not list or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError(f"Expected 1 to {MAX_STEPS} steps")
    kinds = {}
    for step in steps:
        if type(step) is not dict:
            raise ValueError("Each step must be an object")
        name, op = step.get("id"), step.get("op")
        if type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name) or name in kinds:
            raise ValueError("Step names must be unique short lowercase identifiers")
        if op == "sample":
            values = step.get("values")
            if (set(step) != {"id", "op", "values"} or type(values) is not list
                    or not 3 <= len(values) <= MAX_OBSERVATIONS
                    or any(type(x) not in (int, float) or not abs(x) <= 1e12 for x in values)):
                raise ValueError(f"Expected 3 to {MAX_OBSERVATIONS} numbers with magnitude <= 1e12")
        else:
            allowed = {"omit_max": ("sample",), "difference": ("sample", "omit_max"),
                       "sensitivity": ("difference",)}
            deps = step.get("inputs")
            if (type(op) is not str or op not in allowed or set(step) != {"id", "op", "inputs"}
                    or type(deps) is not list or len(deps) != (1 if op == "omit_max" else 2)
                    or any(type(key) is not str or kinds.get(key) not in allowed[op] for key in deps)
                    or len(set(deps)) != len(deps)):
                raise ValueError(f"Invalid operation or dependencies at {name}")
        kinds[name] = op


def brief(plan):
    if type(plan) is not dict or set(plan) != {"title", "criteria", "steps"}:
        raise ValueError("Expected title, criteria and steps")
    validate(plan["steps"])
    return dict(title=plan["title"], criteria=plan["criteria"], model="campaign",
                description="CPU campaign v1\n" + "\n".join(
                    json.dumps(step, allow_nan=False) for step in plan["steps"]))


def calculate(step, results, check):
    op = step["op"]
    inputs = [results[key] for key in step.get("inputs", [])]
    if op in ("sample", "omit_max"):
        data = step["values"] if op == "sample" else sorted(inputs[0]["values"])[:-1]
        return {"values": data, "text": f"n={len(data)}, mean={statistics.mean(data):.3f}, "
                f"median={statistics.median(data):.3f}"}
    if op == "difference":
        a, b = (item["values"] for item in inputs)
        diff = statistics.mean(a) - statistics.mean(b)
        rnd = random.Random(42)
        draws = []
        for i in range(RESAMPLES):
            if i % 50 == 0:
                check()
            draws.append(math.fsum(rnd.choices(a, k=len(a))) / len(a)
                         - math.fsum(rnd.choices(b, k=len(b))) / len(b))
        q = statistics.quantiles(draws, n=40, method="inclusive")
        return {"diff": diff, "text": f"mean difference={diff:.3f}, "
                f"95% percentile bootstrap interval [{q[0]:.3f}, {q[-1]:.3f}]"}
    first, second = (item["diff"] for item in inputs)
    sign = lambda x: (x > 0) - (x < 0)
    change = "changed" if sign(first) != sign(second) else "unchanged"
    return {"text": f"estimate moved by {second-first:.3f}, direction {change}"}


def checkpoint(path, results):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(results, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def run(task, progress, timeout, directory, origin):
    deadline = time.monotonic() + timeout
    def check():
        if time.monotonic() >= deadline:
            raise TimeoutError("Campaign time limit reached")

    lines = task["description"].splitlines()
    if not lines or lines[0] != "CPU campaign v1":
        raise ValueError("Expected a CPU campaign v1 brief")
    steps = [json.loads(line) for line in lines[1:]]
    validate(steps)
    # Hash the immutable plan and review round. A new review always starts fresh.
    key = [origin, task["id"], task["description"], len(task.get("submissions", []))]
    name = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / (name + ".json")
    results = json.loads(path.read_text()) if path.exists() else {}
    if type(results) is not dict or list(results) != [s["id"] for s in steps][:len(results)]:
        raise ValueError("Invalid campaign checkpoint. Inspect the local checkpoint directory.")
    report = []
    for position, step in enumerate(steps, 1):
        check()
        label = step["id"]
        state = "Resuming" if label in results else "Running"
        progress(f"{state} {position}/{len(steps)} · {label} ({step['op']})")
        check()
        if label not in results:
            results[label] = calculate(step, results, check)
            checkpoint(path, results)
        deps = ", ".join(step.get("inputs", []))
        source = f" ({step['op']} of {deps})" if deps else ""
        report.append(f"{label}{source} · {results[label]['text']}")
    check()
    if any(step["op"] == "difference" for step in steps):
        report.append(f"\nDifferences use first minus second in input units. "
                      f"{RESAMPLES} resamples with replacement per comparison, seed 42. "
                      "Intervals assume independent observations and independent groups. "
                      "Small samples and outliers can make these estimates unstable.")
    report.append("Descriptive evidence only. Removing a maximum is a sensitivity check, "
                  "not grounds for discarding data. Review criteria manually.")
    path.unlink(missing_ok=True)
    return {"findings": "\n".join(report), "artifacts": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("post", "example"))
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--url", default=board_url())
    args = parser.parse_args()
    if args.action == "example":
        print(json.dumps(EXAMPLE, indent=2))
        return
    plan = json.loads(args.plan.read_text()) if args.plan else EXAMPLE
    task = api(args.url, **brief(plan))
    print(f"Posted CPU campaign #{task['id']}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(f"Campaign stopped: {exc}")
