"""Build nested time splits for an extended M4 test. No test rows go to providers."""

import csv
import hashlib
import json
import random
from pathlib import Path
from urllib.request import urlopen

from .m4 import TEST_SHA256, TRAIN_SHA256

SPECS = {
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


def prepare(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, (h, s, a, b) in SPECS.items():
        rows = {k: v[-960:] for k, v in source(root, name, "Train", a) if len(v) >= 365}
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
        (dest / "info.json").write_text(json.dumps(summary))
        print(summary)


if __name__ == "__main__":
    import sys

    prepare(Path(sys.argv[1]))
