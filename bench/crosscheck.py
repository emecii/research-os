"""Host-only audit of split boundaries and final forecast scores.

Start from checksum-pinned public series and reproduce the chronological split
without calling prepare() or the ordinary judge. Use decimal arithmetic on the
submitted CSV values. No candidate is executed and no score goes to a worker.
"""

import csv
import json
import random
from decimal import Decimal, DecimalException, localcontext
from pathlib import Path

from .challenges import NEW_TASKS, SPECS, source


def _read(path, *, padded=False):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("Missing, linked or oversized CSV")
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.reader(handle, strict=True)
        width = len(next(rows, ()))
        if not 2 <= width <= 2048:
            raise ValueError("Incorrect CSV header")
        for row in rows:
            if len(row) != width or not row[0] or row[0] in result:
                raise ValueError("Missing or repeated ID or incorrect column count")
            key, *values = row
            if padded:
                while values and values[-1] == "":
                    values.pop()
            result[key] = values
    if not result:
        raise ValueError("Empty CSV")
    return result


def _reference(data_dir):
    """Reconstruct the initial prefix, then walk forward through four windows."""
    data = Path(data_dir)
    info = json.loads((data / "info.json").read_text())
    name = info.get("name")
    if name not in SPECS:
        raise ValueError("Unrecognized M4 challenge")
    h, season, train_hash, test_hash = SPECS[name]
    for split in ("Train", "Test"):
        path = data.parent / f"{name}-{split}.csv"
        if not path.is_file() or path.is_symlink():
            raise ValueError("Stage both official files before offline verification")
    minimum = 7 * h // 2 + max(100, season * 3) if name in NEW_TASKS else 365
    histories = {
        key: row[-960:]
        for key, row in source(data.parent, name, "Train", train_hash)
        if len(row) >= minimum
    }
    if name in NEW_TASKS:
        ids = random.Random(371226).sample(sorted(histories), 192)
        if info.get("cohort") == "autopilot04":
            pool = set(histories).difference(ids)
            pool.difference_update(random.Random(381226).sample(sorted(pool), 64))
            ids = random.Random(401226).sample(sorted(pool), 192)
        histories = {key: histories[key] for key in ids}
    if name == "Daily":
        sample = random.Random(241226).sample(sorted(histories), 256)
        histories = {k: histories[k] for k in sample}
    holdouts = dict(source(data.parent, name, "Test", test_hash))
    if not histories or any(len(holdouts.get(k, ())) != h // 2 for k in histories):
        raise ValueError("Invalid official coverage or horizon")
    combined = {k: histories[k] + holdouts[k] for k in histories}
    if (
        info.get("n") != len(histories)
        or info.get("season") != season
        or info.get("h") != h
        or info.get("minimum") != min(map(len, combined.values())) - 4 * h
        or info.get("max") != max(map(len, combined.values())) - h
    ):
        raise ValueError("Incorrect cohort or challenge metadata")
    cutoffs = {k: len(values) - 4 * h for k, values in combined.items()}
    for split in ("early", "dev", "audit", "final"):
        prefixes = _read(data / f"{split}.csv", padded=True)
        targets = _read(data / f"{split}-target.csv")
        if prefixes.keys() != combined.keys() or targets.keys() != combined.keys():
            raise ValueError(f"Wrong series cohort in {split}")
        for key, values in combined.items():
            start = cutoffs[key]
            if (
                start <= season
                or prefixes[key] != values[:start]
                or targets[key] != values[start : start + h]
            ):
                raise ValueError(
                    f"History or target crosses the expected {split} boundary"
                )
            cutoffs[key] += h
    return season, h, combined


def check_splits(data_dir):
    """Validate against official inputs without emitting any observed values."""
    season, h, combined = _reference(data_dir)
    return {"series": len(combined), "horizon": h, "season": season, "windows": 4}


def _score(y, estimates, scale):
    total_absolute = Decimal(0)
    total_symmetric = Decimal(0)
    for true, pred in zip(y, estimates, strict=True):
        error = abs(true - pred)
        total_absolute += error
        if true or pred:
            total_symmetric += 200 * error / (abs(true) + abs(pred))
    return total_symmetric / len(y), total_absolute / (len(y) * scale)


def crosscheck(data_dir, predictions_path):
    """Return independent final metrics. Raise on data drift or undefined scores."""
    try:
        season, horizon, combined = _reference(data_dir)
        return calculate(season, horizon, combined, predictions_path)
    except (DecimalException, csv.Error) as exc:
        raise ValueError("Invalid forecast values or CSV encoding") from exc


def calculate(season, horizon, combined, predictions_path):
    try:
        forecasts = _read(predictions_path)
        if forecasts.keys() != combined.keys():
            raise ValueError("Wrong prediction cohort")
        totals = [Decimal(0)] * 4
        with localcontext() as ctx:
            ctx.prec = 40
            for key, all_values in combined.items():
                train = list(map(Decimal, all_values[:-horizon]))
                actual = list(map(Decimal, all_values[-horizon:]))
                predicted = list(map(Decimal, forecasts[key]))
                if len(predicted) != horizon or not all(
                    x.is_finite() for x in predicted
                ):
                    raise ValueError("Expect one finite prediction for each step")
                naive = (train[-season:] * ((horizon + season - 1) // season))[:horizon]
                scale = sum(abs(a - b) for a, b in zip(train, train[season:])) / (
                    len(train) - season
                )
                if not scale:
                    raise ValueError("Undefined MASE denominator")
                scores = (
                    *_score(actual, predicted, scale),
                    *_score(actual, naive, scale),
                )
                totals = [a + b for a, b in zip(totals, scores)]
            means = [float(t / len(combined)) for t in totals]
            if not all(0 <= m < float("inf") for m in means):
                raise ValueError("Unsupported score magnitude")
            return dict(
                zip(("smape", "mase", "baseline_smape", "baseline_mase"), means)
            )
    except (DecimalException, csv.Error) as exc:
        raise ValueError("Invalid forecast values or CSV encoding") from exc
