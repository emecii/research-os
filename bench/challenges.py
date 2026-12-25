"""Build nested time splits for an extended M4 test. No test rows go to providers."""

import csv
import hashlib
import json
import random
from pathlib import Path
from urllib.request import urlopen

from .m4 import TEST_SHA256, TRAIN_SHA256

NEW_TASKS = ("Weekly", "Monthly", "Quarterly")
SPECS = {
    "Weekly": (
        26,
        52,
        "d478d3f6ed673e6ed3c2cb0fbed5425f72eedd51318ebebeb0b5ecfcefc37714",
        "3b2bc4be8e636e802260dcd843ca3c5da40536a1fbe1ecb3229a97dae4f44688",
    ),
    "Monthly": (
        36,
        12,
        "63aaa56198b4a22279a2fec541f56921f3bed6d8e0f84e550206df9276f2e9b9",
        "5e3538bf23b4a09f4078180c3e2b34859f0382e1c4f22564affc1797e8f3f48f",
    ),
    "Quarterly": (
        16,
        4,
        "4450678cd493aa965c14bde984a5b62a66d8c3b2f7af1e53779bc91ff008ccdc",
        "bf1cab3b969a744c220cdc148e3829803eaa5da2754270fc4f376e775cd7d0ae",
    ),
    "Hourly": (96, 24, TRAIN_SHA256, TEST_SHA256),
    "Daily": (
        28,
        7,
        "78e94591c60c06309f1e544fd7b2ccba28f3616b01913dd336a1d1d98483a1ec",
        "633b0815626ae266d36872c4d53e95eb93ee8d43e79587fceec519eba3e6b05e",
    ),
}


def source(root, name, split, digest):
    path = root / f"{name}-{split}.csv"
    if not path.exists():
        url = f"https://raw.githubusercontent.com/Mcompetitions/M4-methods/master/Dataset/{split}/{name}-{split.lower()}.csv"
        with urlopen(url, timeout=90) as r:
            raw = r.read(100_000_001)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Unexpected M4 download")
        path.write_bytes(raw)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Changed M4 data")
    with path.open() as f:
        reader = csv.reader(f)
        next(reader)
        for key, *v in reader:
            while v and v[-1] in ("", "NA"):
                v.pop()
            yield key, v


def write(path, rows):
    n = max(map(len, rows.values()))
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", *range(1, n + 1)])
        for k, v in rows.items():
            w.writerow([k, *v, *([""] * (n - len(v)))])


def prepare(root, names=("Hourly", "Daily"), *, fresh=False):
    root.mkdir(exist_ok=True, parents=True)
    for name in names:
        h, s, a, b = SPECS[name]
        minimum = 7 * h // 2 + max(100, 3 * s) if name in NEW_TASKS else 365
        rows = {
            k: v[-960:] for k, v in source(root, name, "Train", a) if len(v) >= minimum
        }
        if name in NEW_TASKS:
            ids = random.Random(371226).sample(sorted(rows), 192)
            if fresh:
                remaining = sorted(set(rows) - set(ids))
                transfer = random.Random(381226).sample(remaining, 64)
                ids = random.Random(401226).sample(
                    sorted(set(remaining) - set(transfer)), 192
                )
            rows = {k: rows[k] for k in sorted(ids)}
        if name == "Daily":
            rows = {
                k: rows[k]
                for k in sorted(random.Random(241226).sample(sorted(rows), 256))
            }
        test = dict(source(root, name, "Test", b))
        if any(len(test[k]) != h // 2 for k in rows):
            raise ValueError("Unexpected horizon")
        dest = root / name
        dest.mkdir(exist_ok=True)
        full = {k: v + test[k] for k, v in rows.items()}
        for i, part in enumerate(["final", "audit", "dev", "early"]):
            write(
                dest / (part + ".csv"), {k: v[: -(i + 1) * h] for k, v in full.items()}
            )
            write(
                dest / (part + "-target.csv"),
                {k: v[-(i + 1) * h : (-i * h or None)] for k, v in full.items()},
            )
        summary = {
            "name": name,
            "n": len(rows),
            "h": h,
            "season": s,
            "minimum": min(map(len, rows.values())) - h * 7 // 2,
            "max": max(map(len, rows.values())) - h // 2,
        }
        if fresh:
            summary["cohort"] = "autopilot04"
        (dest / "info.json").write_text(json.dumps(summary))
        print(summary)


if __name__ == "__main__":
    import sys

    prepare(Path(sys.argv[1]))
