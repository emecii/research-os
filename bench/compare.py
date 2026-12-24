"""Compare matched M4 suites. Positive error deltas mean a regression."""

import argparse
import json
import math
from pathlib import Path

from .suite import ARMS, TASKS


def index(rows):
    data = {(r["problem"], r["arm"]): r for r in rows}
    if len(rows) != len(data) or set(data) != {
        (p, a) for p in TASKS.values() for a in ARMS.values()
    }:
        raise ValueError("Expected exactly one result per task and workflow")
    return data


def compare(previous, current):
    old, new = index(previous), index(current)
    changes = []
    for key in sorted(old):
        a, b = old[key], new[key]
        row = {"problem": key[0], "arm": key[1], "regressions": []}
        if a["status"] == "ok" and b["status"] != "ok":
            row["regressions"].append("incomplete")
        if a.get("replay") and not b.get("replay"):
            row["regressions"].append("replay")
        if a.get("independent") and not b.get("independent"):
            row["regressions"].append("verification")
        if a["status"] == b["status"] == "ok":
            for k in ("baseline_smape", "baseline_mase"):
                if not math.isclose(a[k], b[k], rel_tol=1e-10):
                    raise ValueError("Mismatched reference scores")
            for k in ("smape", "mase", "tokens", "seconds"):
                row["delta_" + k] = b[k] - a[k]
            if row["delta_smape"] > 0:
                row["regressions"].append("higher primary error")
        changes.append(row)
    return changes


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("previous", type=Path)
    p.add_argument("current", type=Path)
    p.add_argument("--fail-on-regression", action="store_true")
    args = p.parse_args()
    result = compare(
        json.loads(args.previous.read_text()), json.loads(args.current.read_text())
    )
    print(json.dumps(result, indent=2))
    if args.fail_on_regression and any(r["regressions"] for r in result):
        raise SystemExit(1)
