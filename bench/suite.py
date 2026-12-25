"""Verify six frozen submissions and render a local suite. No provider calls."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

from .lab import save
from .suite_report import render
from .verification import verify

TASKS = {"Hourly": "M4 Hourly 96h", "Daily": "M4 Daily 28d"}
ARMS = {"codex": "Codex", "claude": "Claude Code", "studio": "Research OS"}


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def confirmed(first, other):
    for k in ("smape", "mase", "baseline_smape", "baseline_mase"):
        if not math.isclose(first[k], other[k], rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError("Independent calculation disagrees: " + k)


def score_one(base, name, arm, *, tasks=TASKS, arms=ARMS):
    from .crosscheck import crosscheck

    data = base / "data" / name
    d = base / (name + "-" + arm)
    info = read(data / "info.json")
    submitted = list(d.glob("*/candidate.py"))
    row = {
        "problem": tasks[name],
        "arm": arms[arm],
        "trial": 1,
        "attempts": len(submitted),
        "issues": [],
    }
    if (d / "failure.json").exists():
        row.update(
            status="failed", seconds=read(d / "failure.json")["seconds"], tokens=None
        )
        if (d / "usage.json").exists():
            row["tokens"] = read(d / "usage.json")["tokens"]
        if (d / "team.json").exists():
            row["tokens"] = read(d / "team.json")["tokens"]
        return row
    lock = read(d / "locked.json")
    if lock["chosen"] not in ("1", "2", "3", "explore", "challenge", "refine"):
        raise ValueError("Invalid choice")
    if lock["source_sha256"] != digest(d / lock["chosen"] / "candidate.py"):
        raise ValueError("Program changed")
    row.update(
        status="ok",
        seconds=read(d / "finished.json")["seconds"],
        tokens=lock["usage"]["tokens"],
        model=lock["usage"]["model"],
        validation_smape=lock["score"],
        chosen=lock["chosen"],
        locked_seconds=lock["seconds"],
    )
    if row["seconds"] > 1800 or row["tokens"] > 100000 or row["attempts"] > 3:
        row.update(status="over_budget")
        return row
    if lock["usage"].get("fallback"):
        row.update(status="missing_native_tools")
        return row

    def judge(part):
        return verify(
            data / (part + ".csv"),
            data / (part + "-target.csv"),
            d / part / "predictions.csv",
            info["season"],
        )

    audit = judge("audit")
    test = judge("final")
    if not audit["ok"] or not test["ok"]:
        raise ValueError("Invalid submission")
    independent = crosscheck(data, d / "final/predictions.csv")
    confirmed(test, independent)
    row.update(
        {
            k: test[k]
            for k in (
                "smape",
                "mase",
                "baseline_smape",
                "baseline_mase",
                "wins",
                "ties",
                "losses",
                "median_gain_pp",
                "beats_baseline",
            )
        }
    )
    row.update(
        audit_smape=audit["smape"],
        audit_baseline_smape=audit["baseline_smape"],
        issues=test["flags"],
        independent=True,
    )
    row["replay"] = (
        all(
            digest(d / "final" / p) == digest(d / "replay" / p)
            for p in ("predictions.csv", "report.json")
        )
        and read(d / "final/receipt.json")["image_id"]
        == read(d / "replay/receipt.json")["image_id"]
    )
    row["forecast_sha256"] = digest(d / "final/predictions.csv")
    save(
        d / "judgement.json", {"independent": independent, "test": test, "audit": audit}
    )
    return row


def report(base):
    for name in TASKS:
        for arm in ARMS:
            if not any(
                (base / (name + "-" + arm) / p).exists()
                for p in ("finished.json", "failure.json")
            ):
                raise ValueError(
                    "Wait for every trial to finish before opening the judge"
                )
    rows = [score_one(base, n, a) for n in TASKS for a in ARMS]
    save(base / "results.json", rows)
    with (base / "results.csv").open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        w.writeheader()
        w.writerows(rows)
    (base / "report.html").write_text(render(rows))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    opts = parser.parse_args()
    report(opts.root)
