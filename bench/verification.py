"""Train-only M32 diagnostics and an independent M33 M4 judge.

The research worker can call sanity() before freezing a forecast. verify() belongs
only on the host after freezing. This implementation shares neither parsing nor
arithmetic with the primary judge and never executes a submitted program.
"""

import csv
import math
import random
import stat
import statistics
from pathlib import Path


def _rows(path, role, width=None):
    """Stream large padded histories, reject malformed fields and ambiguous IDs."""
    train = role == "Training"
    file = Path(path)
    meta = file.lstat()
    if (
        not stat.S_ISREG(meta.st_mode)
        or meta.st_size > (512 if train else 16) * 1024**2
    ):
        raise ValueError(f"{role} CSV must be a regular file within the size limit.")
    seen = set()
    with file.open("r", encoding="utf-8-sig", newline="") as fp:
        reader = csv.reader(fp, strict=True)
        fields = len(next(reader, ())) - 1
        if not 1 <= fields <= (32768 if train else 512):
            raise ValueError(f"{role} CSV needs an ID column and numeric columns.")
        if width is not None and fields != width:
            raise ValueError(
                f"{role} CSV requires an ID and exactly {width} values per row."
            )
        for line, row in enumerate(reader, 2):
            # Official Daily train rows may omit most trailing padding.
            if not (2 <= len(row) <= fields + 1 if train else len(row) == fields + 1):
                raise ValueError(f"{role} row {line} does not match its header width.")
            key = row[0]
            if not key or len(key) > 128 or key.strip() != key or key in seen:
                raise ValueError(f"{role} row {line} has an invalid or repeated ID.")
            seen.add(key)
            if train:
                while len(row) > 1 and row[-1].strip() in ("", "NA"):
                    row.pop()
            try:
                numbers = tuple(map(float, row[1:]))
            except ValueError:
                raise ValueError(
                    f"{role} row {line} has missing or nonnumeric values. Use a CSV parser and remove only trailing training padding."
                ) from None
            if not numbers or not all(map(math.isfinite, numbers)):
                raise ValueError(
                    f"{role} row {line} needs finite numbers. Check blank cells, NaN and infinity."
                )
            yield key, numbers
    if not seen:
        raise ValueError(f"{role} CSV contains no observations.")


def _check(train_path, predictions_path, season, horizon, actual=None):
    if type(season) is not int or season < 1 or type(horizon) is not int or horizon < 1:
        raise ValueError("Season and horizon must be positive integers.")
    forecasts = dict(_rows(predictions_path, "Prediction", horizon))
    count = len(forecasts)
    zeros = constant = copies = negative = 0
    length_min = math.inf
    length_max = 0
    scores = []
    for key, hist in _rows(train_path, "Training"):
        if key not in forecasts or (actual is not None and key not in actual):
            raise ValueError(
                "Use all training IDs exactly once, preserving their spelling."
            )
        if len(hist) <= season:
            raise ValueError("Each training history must span more than one season.")
        length_min = min(length_min, len(hist))
        length_max = max(length_max, len(hist))
        pred = forecasts.pop(key)
        base = tuple(hist[-season + (i % season)] for i in range(horizon))
        copies += pred == base
        zeros += pred.count(0.0)
        constant += pred.count(pred[0]) == horizon
        negative += min(pred) < 0 and min(hist) >= 0
        if actual is not None:
            target = actual.pop(key)
            scale = statistics.fmean(
                abs(hist[j] - hist[j - season]) for j in range(season, len(hist))
            )
            if not math.isfinite(scale) or scale <= 0:
                raise ValueError(
                    "Seasonal MASE is undefined for a nonfinite or zero historical scale."
                )
            scores.append(
                (*_errors(pred, target, scale), *_errors(base, target, scale))
            )
    if forecasts or actual:
        raise ValueError("Remove extra IDs that are absent from training.")
    alerts = {}
    if zeros == count * horizon:
        alerts["all_zero"] = (
            "Every forecast is zero. Check quoted CSV values, failed numeric conversions and missing-value defaults."
        )
    if constant == count and horizon > 1:
        alerts["all_constant"] = (
            "Every series has a flat forecast. Check time indexing and whether the final value was broadcast."
        )
    if copies == count:
        alerts["baseline_copy"] = (
            "Forecasts reproduce seasonal repetition exactly. Verify the chosen method and claim no improvement if intentional."
        )
    if negative:
        alerts["negative"] = (
            "Some nonnegative histories have negative forecasts. Check domain constraints using training data only."
        )
    feedback = (
        " ".join(alerts.values())
        or "Forecast structure and training ID coverage passed. Accuracy remains unassessed."
    )
    result = {
        "ok": True,
        "errors": [],
        "warnings": list(alerts.values()),
        "flags": list(alerts),
        "feedback": feedback,
        "series": count,
        "horizon": horizon,
        "season": season,
        "zero_count": zeros,
        "constant_series": constant,
        "baseline_copies": copies,
        "negative_series": negative,
        "min_history": length_min,
        "max_history": length_max,
    }
    if scores:
        result.update(_summary(scores))
        result["feedback"] = (
            " ".join(alerts.values())
            or "Scores independently recomputed on held-out values."
        )
    return result


def _errors(pred, target, scale):
    # Scale pairs only when the original denominator would overflow.
    def ratio(x, y):
        denominator = abs(x) + abs(y)
        if not denominator:
            return 0.0
        if math.isfinite(denominator):
            return abs(x - y) / denominator
        big = max(abs(x), abs(y))
        a, b = x / big, y / big
        return abs(a - b) / (abs(a) + abs(b))

    percentage = 200 * statistics.fmean(ratio(x, y) for x, y in zip(pred, target))
    scaled = statistics.fmean(abs(x - y) / scale for x, y in zip(pred, target))
    if not math.isfinite(scaled):
        raise ValueError("Scaled forecast error exceeds the supported numeric range.")
    return percentage, scaled


def _summary(scores):
    smape, mase, baseline_smape, baseline_mase = map(statistics.fmean, zip(*scores))
    gains = [b - s for s, _, b, _ in scores]
    # Descriptive sensitivity only. Correlated series can shift together.
    rng = random.Random(241226)
    samples = sorted(
        statistics.fmean(rng.choices(gains, k=len(gains))) for _ in range(500)
    )
    return {
        "smape": smape,
        "mase": mase,
        "baseline_smape": baseline_smape,
        "baseline_mase": baseline_mase,
        "wins": sum(g > 0 for g in gains),
        "ties": gains.count(0.0),
        "losses": sum(g < 0 for g in gains),
        "mean_gain_pp": statistics.fmean(gains),
        "median_gain_pp": statistics.median(gains),
        "resampled_gain_p025_p975_pp": [samples[12], samples[487]],
        "resampling": "500 paired resamples of whole series. Descriptive only, as series may be correlated.",
        "beats_baseline": smape < baseline_smape and mase <= baseline_mase,
    }


def _failure(exc):
    # Do not echo untrusted cells, file paths or OS messages to a worker.
    if isinstance(exc, OSError):
        message = "Could not read a required CSV. Check the filename and permissions."
    elif isinstance(exc, (csv.Error, UnicodeError)):
        message = "Use UTF-8 CSV with valid quotation marks."
    elif isinstance(exc, OverflowError):
        message = "Forecast magnitude exceeds the supported numeric range."
    else:
        message = str(exc)
    return {
        "ok": False,
        "flags": ["invalid"],
        "errors": [message],
        "warnings": [],
        "feedback": message,
    }


def sanity(train_path, predictions_path, season, horizon):
    """Return training-only diagnostics. Warning flags retain valid negative results."""
    try:
        return _check(train_path, predictions_path, season, horizon)
    except (OSError, ValueError, csv.Error, OverflowError) as exc:
        return _failure(exc)


def verify(train_path, test_path, predictions_path, season: int):
    """Host-only. Recompute sMAPE, seasonal MASE and paired gains by series ID."""
    try:
        actual = dict(_rows(test_path, "Test"))
        return _check(
            train_path,
            predictions_path,
            season,
            len(next(iter(actual.values()))),
            actual,
        )
    except (OSError, ValueError, csv.Error, OverflowError) as exc:
        return _failure(exc)
