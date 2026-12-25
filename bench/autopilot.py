"""Study 04. Fresh cohorts and unattended mixed-provider experiment selection."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import fmean

from .challenges import prepare
from .crosscheck import check_splits
from .lab import save
from .suite import read, score_one

TASKS = {"Monthly": "Monthly", "Quarterly": "Quarterly"}
ARMS = {"codex": "Codex", "claude": "Claude Code", "autopilot": "Autopilot"}
POLICY = Path(__file__).resolve().parents[1] / "desktop/offline/autopilot.js"


def select(trials):
    # Only numeric validation data enters the policy. Never evaluate generated source here.
    payload = [
        {"role": t["role"], "score": t["score"] if t["status"] == "ok" else None}
        for t in trials
    ]
    script = "const p=require(process.argv[1]);console.log(JSON.stringify(p.rankValidated(JSON.parse(process.argv[2]))))"
    return json.loads(
        subprocess.check_output(
            ["node", "-e", script, str(POLICY), json.dumps(payload, allow_nan=False)],
            timeout=5,
        )
    )


def launch(base, arms):
    from .contest import compete

    if not arms or len(set(arms)) != len(arms) or not set(arms) <= set(ARMS):
        raise ValueError("Invalid or duplicate arm")
    for name in TASKS:
        data = base / "data" / name
        if read(data / "info.json").get("cohort") != "autopilot04":
            raise ValueError("Prepare the fresh cohort first")
        check_splits(data)
        if any((base / f"{name}-{arm}").exists() for arm in arms):
            raise FileExistsError("Preserve previous runs")
    with ThreadPoolExecutor(6) as pool:
        for future in [pool.submit(compete, base, n, a) for n in TASKS for a in arms]:
            future.result()


def summarize(rows):
    if len(rows) != 6 or {(r["problem"], r["arm"]) for r in rows} != {
        (n, a) for n in TASKS for a in ARMS.values()
    }:
        raise ValueError("Expected all six runs")
    output = {}
    for label in ARMS.values():
        group = [r for r in rows if r["arm"] == label]
        complete = [
            r
            for r in group
            if r["status"] == "ok"
            and r["independent"]
            and r["replay"]
            and not r["issues"]
        ]
        output[label] = {
            "verified": len(complete),
            "tokens": sum(r["tokens"] for r in group)
            if all(r["tokens"] is not None for r in group)
            else None,
            "mean_seconds": fmean(r["seconds"] for r in group),
            "unattended_verified": sum(r["human_replies"] == 0 for r in complete),
            **{
                k: fmean(r[k] for r in complete)
                if len(complete) == len(group)
                else None
                for k in ("smape", "mase")
            },
        }
    return output


def score(base):
    for name in TASKS:
        for arm in ARMS:
            d = base / f"{name}-{arm}"
            if not any((d / f).is_file() for f in ("finished.json", "failure.json")):
                raise ValueError("Wait for all trials before scoring")
    rows = []
    for name in TASKS:
        for arm in ARMS:
            row = score_one(base, name, arm, tasks=TASKS, arms=ARMS)
            # This protocol has no input channel after launch. Count unsuccessful
            # runs in the denominator even if no human ever intervened.
            row["human_replies"] = 0
            rows.append(row)
    save(base / "results.json", rows)
    save(base / "summary.json", summarize(rows))
    print(json.dumps(summarize(rows), indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "run", "score"])
    p.add_argument("root", type=Path)
    p.add_argument("--arms", nargs="+", choices=list(ARMS), default=list(ARMS))
    args = p.parse_args()
    if args.action == "prepare":
        prepare(args.root / "data", TASKS, fresh=True)
    elif args.action == "run":
        launch(args.root, args.arms)
    else:
        score(args.root)
