"""Offline judge for the archived M4 hourly task. Run outside participant sandboxes."""

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path

# https://github.com/Mcompetitions/M4-methods/tree/master/Dataset
TRAIN_SHA256 = "ea59b7783573c49077a835ab6465c7d66f1474783360f310988a9a737fbca62f"
TEST_SHA256 = "71a57fccb15e534d973626ada4fb87febf789e9317715b7cc6dd3b5f90db6f42"
HORIZON = 48
SEASON = 24
IDS = frozenset(f"H{i}" for i in range(1, 415))


def _read(path, digest=None, training=False):
    # Hash the same bytes we parse. Bound participant input before decoding.
    with Path(path).open("rb") as stream:
        raw = stream.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("CSV exceeds the 4 MB judge limit")
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"M4 source checksum mismatch for {Path(path).name}")
    data = {}
    try:
        rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(rows, [])
        if len(header) != (961 if training else HORIZON + 1):
            raise ValueError("Unexpected column count in CSV header")
        for line, row in enumerate(rows, 2):
            if len(row) != len(header):
                raise ValueError(f"Wrong number of columns on row {line}")
            key, *cells = row
            if key not in IDS or key in data:
                raise ValueError(f"Unexpected or repeated series on row {line}")
            if training:
                while cells and cells[-1] in ("", "NA"):
                    cells.pop()
            try:
                values = tuple(map(float, cells))
            except ValueError:
                raise ValueError(f"Non-numeric entry on row {line}") from None
            if not all(map(math.isfinite, values)):
                raise ValueError(f"Non-finite entry on row {line}")
            data[key] = values
    except csv.Error as exc:
        raise ValueError("Malformed CSV") from exc
    if data.keys() != IDS:
        raise ValueError("Expected all 414 M4 hourly IDs exactly once")
    return data


def _metrics(actual, forecast, scale):
    # Both-zero terms contribute zero. Divide before multiplying to avoid overflow.
    terms = [
        abs(y - p) / (abs(y) + abs(p)) if y or p else 0.0
        for y, p in zip(actual, forecast)
    ]
    smape = math.fsum(terms) * (200 / HORIZON)
    mase = math.fsum((abs(y - p) / HORIZON) / scale for y, p in zip(actual, forecast))
    return smape, mase


def score(train_path, test_path, pred_path):
    """Mean per-series errors and strict sMAPE wins against daily repetition."""
    train = _read(train_path, TRAIN_SHA256, training=True)
    test = _read(test_path, TEST_SHA256)
    pred = _read(pred_path)
    zero_count = 0
    copies = 0
    results = []
    for key, history in train.items():
        scale = math.fsum(abs(a - b) for a, b in zip(history[SEASON:], history)) / (
            len(history) - SEASON
        )
        if scale <= 0:
            raise ValueError(f"Undefined seasonal MASE for {key}")
        daily = history[-SEASON:] * 2
        zero_count += sum(x == 0 for x in pred[key])
        copies += pred[key] == daily
        try:
            results.append(
                (
                    *_metrics(test[key], pred[key], scale),
                    *_metrics(test[key], daily, scale),
                )
            )
        except OverflowError:
            raise ValueError("Forecast magnitude exceeds scoring range") from None
    scores = [math.fsum(x / len(results) for x in col) for col in zip(*results)]
    wins = sum(s < b for s, _, b, _ in results)
    ties = sum(s == b for s, _, b, _ in results)
    return {
        "zero_count": zero_count,
        "baseline_copies": copies,
        "smape": scores[0],
        "mase": scores[1],
        "baseline_smape": scores[2],
        "baseline_mase": scores[3],
        "wins": wins,
        "ties": ties,
        "losses": len(results) - wins - ties,
        "series": len(results),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("train", "test", "predictions"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            score(args.train, args.test, args.predictions), indent=2, allow_nan=False
        )
    )
