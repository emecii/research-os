"""Research Bench 03. Keep the judge sealed until all workflows have finished."""

import argparse
import csv
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import fmean, median

from .challenges import NEW_TASKS, SPECS, prepare, source, write
from .contest import compete
from .crosscheck import calculate, check_splits
from .lab import run, save
from .suite import ARMS, confirmed, digest, read, score_one

TASKS = {n: n for n in NEW_TASKS}
RUNNERS = {**ARMS, "fast": "Fast path"}


def summary(rows):
    pairs = {(r["problem"], r["arm"]): r for r in rows}
    if len(rows) != 12 or set(pairs) != {
        (n, a) for n in TASKS for a in RUNNERS.values()
    }:
        raise ValueError("Expected one entry per runner and problem")
    if not all(
        r["status"] == "ok" and r.get("independent") and r.get("replay") for r in rows
    ):
        return {"pass": False, "incomplete": True}

    def group(a, k):
        return [pairs[n, RUNNERS[a]][k] for n in TASKS]

    def ratio(k, f=fmean):
        return f(group("fast", k)) / f(group("studio", k))

    worst = max(x / y for x, y in zip(group("fast", "smape"), group("studio", "smape")))
    return {
        "pass": ratio("seconds", median) <= 0.5
        and ratio("smape") <= 1.02
        and ratio("mase") <= 1.02
        and worst <= 1.05,
        "median_time_ratio": ratio("seconds", median),
        "smape_ratio": ratio("smape"),
        "mase_ratio": ratio("mase"),
        "worst_smape_ratio": worst,
        "arms": {
            label: {
                "median_seconds": median(group(a, "seconds")),
                "tokens": sum(group(a, "tokens")),
                "smape": fmean(group(a, "smape")),
                "mase": fmean(group(a, "mase")),
            }
            for a, label in RUNNERS.items()
        },
    }


def score(base):
    for n in TASKS:
        for arm in RUNNERS:
            root = base / (n + "-" + arm)
            if not any((root / f).exists() for f in ("finished.json", "failure.json")):
                raise ValueError("Trial still open: " + root.name)
    rows = [
        score_one(base, n, a, tasks=TASKS, arms=RUNNERS) for n in TASKS for a in RUNNERS
    ]
    save(base / "results.json", rows)
    save(base / "summary.json", summary(rows))
    with (base / "results.csv").open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        w.writeheader()
        w.writerows(rows)
    return rows


def transfer_data(base, name):
    data = base / "data"
    h, s, a, b = SPECS[name]
    train = {
        k: v[-960:]
        for k, v in source(data, name, "Train", a)
        if len(v) >= 7 * h // 2 + max(100, s * 3)
    }
    used = set(random.Random(371226).sample(sorted(train), 192))
    ids = random.Random(381226).sample(sorted(set(train) - used), 64)
    test = dict(source(data, name, "Test", b))
    whole = {k: train[k] + test[k] for k in ids}
    folder = base / "transfer" / name
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "final.csv", {k: v[:-h] for k, v in whole.items()})
    write(folder / "final-target.csv", {k: v[-h:] for k, v in whole.items()})
    save(folder / "info.json", {"name": name, "h": h, "season": s, "n": len(ids)})
    return folder, whole


def supplement(base):
    rows = read(base / "results.json")
    results = []
    for name in TASKS:
        data, whole = transfer_data(base, name)
        h, s, *_ = SPECS[name]
        for a, label in RUNNERS.items():
            root = base / (name + "-" + a)
            row = next(r for r in rows if r["problem"] == name and r["arm"] == label)
            if row["status"] != "ok":
                continue
            lock = read(root / "locked.json")
            path = root / lock["chosen"] / "candidate.py"
            if digest(path) != lock["source_sha256"]:
                raise ValueError("Program changed")
            out = data / a
            scored = run(data, out, path.read_text(), "final", time.time() + 90)
            if not scored["ok"]:
                raise ValueError(scored["feedback"])
            independent = calculate(s, h, whole, out / "predictions.csv")
            confirmed(scored, independent)
            results.append({"problem": name, "arm": label, **independent})
            if a == "studio":
                team = read(root / "team.json")
                initial = min(
                    (
                        x
                        for x in team["trials"]
                        if x["role"] != "refine" and x["status"] == "ok"
                    ),
                    key=lambda x: x["score"],
                )
                prior = (root / initial["role"] / "candidate.py").read_text()
                before = run(
                    base / "data" / name,
                    data / "before",
                    prior,
                    "final",
                    time.time() + 90,
                )
                save(
                    data / "refinement.json",
                    {
                        "selected": lock["chosen"],
                        "before": initial["role"],
                        "before_smape": before["smape"],
                        "after_smape": row["smape"],
                        "before_mase": before["mase"],
                        "after_mase": row["mase"],
                    },
                )
    save(base / "transfer.json", results)


def launch(base, arms=RUNNERS):
    for n in TASKS:
        check_splits(base / "data" / n)
        if any((base / (n + "-" + a)).exists() for a in arms):
            raise FileExistsError("Use a fresh batch")
    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(compete, base, n, a) for n in TASKS for a in arms]
        for j in jobs:
            j.result()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["prepare", "run", "score", "supplement", "fast", "balanced"]
    )
    parser.add_argument("root", type=Path)
    opts = parser.parse_args()
    if opts.action == "prepare":
        prepare(opts.root / "data", NEW_TASKS)
    elif opts.action == "run":
        launch(opts.root)
    elif opts.action in ("fast", "balanced"):
        launch(opts.root, [opts.action])
        label = "Fast path" if opts.action == "fast" else "Balanced"
        rows = [
            score_one(opts.root, n, opts.action, tasks=TASKS, arms={opts.action: label})
            for n in TASKS
        ]
        save(opts.root / (opts.action + ".json"), rows)
    elif opts.action == "score":
        score(opts.root)
    else:
        supplement(opts.root)
