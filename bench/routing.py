"""Deterministic warm starts with an optional model refinement."""

import json
import math
from pathlib import Path


def recipe(role):
    return (
        Path(__file__).with_name("recipes")
        / {"explore": "seasonal.py", "challenge": "blend.py"}[role]
    ).read_text()


def stop(feedback):
    valid = [x for x in feedback if x["score"] is not None]
    if not valid:
        return False
    best = min(valid, key=lambda x: x["score"])
    try:
        result = json.loads(best["feedback"])
        folds = result["folds"]
        return (
            len(folds) == 2
            and math.isclose(sum(f["smape"] for f in folds) / 2, best["score"])
            and all(
                not f["flags"]
                and f["baseline_smape"] > 0
                and 0 <= f["smape"] <= 0.95 * f["baseline_smape"]
                and 0 <= f["mase"] <= f["baseline_mase"]
                and all(
                    math.isfinite(f[k])
                    for k in ["smape", "mase", "baseline_smape", "baseline_mase"]
                )
                for f in folds
            )
        )
    except (ValueError, TypeError, KeyError, OverflowError):
        return False
