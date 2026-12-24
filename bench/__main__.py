import argparse
import concurrent.futures
import hashlib
import json
import random
from pathlib import Path

from . import m4
from .trial import ARMS, launch, save


def main():
    p = argparse.ArgumentParser(
        description="Run the offline M4 benchmark with local Codex and Claude accounts"
    )
    p.add_argument("dataset", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--run", action="store_true", help="use signed-in providers, 3 trials per arm"
    )
    p.add_argument(
        "--score", action="store_true", help="score only after freezing all trials"
    )
    p.add_argument(
        "--reviews", type=Path, help="merge independent blind audits during scoring"
    )
    a = p.parse_args()
    m4._read(a.dataset / "participant/Train.csv", m4.TRAIN_SHA256, True)
    m4._read(a.dataset / "judge/Test.csv", m4.TEST_SHA256)
    order = random.Random(241226).sample(ARMS, 3)
    schedule = [
        (t, arm, a.out / (str(t) + "-" + arm.replace(" ", "-")))
        for t in range(1, 4)
        for arm in order[t - 1 :] + order[: t - 1]
    ]
    if a.run:
        a.out.mkdir(parents=True, exist_ok=False)
        save(
            a.out / "protocol.json",
            {
                "schedule": [d.name for _, _, d in schedule],
                "tokens": 100000,
                "seconds": 1800,
                "cpus": 2,
                "memory_gb": 4,
                "attempts": 3,
                "brief_sha256": hashlib.sha256(
                    (a.dataset / "participant/research.md").read_bytes()
                ).hexdigest(),
            },
        )
        for t in range(1, 4):
            with concurrent.futures.ThreadPoolExecutor(3) as pool:
                jobs = [
                    pool.submit(launch, a.dataset, d, arm, t)
                    for i, arm, d in schedule
                    if i == t and not d.exists()
                ]
                for j in jobs:
                    j.result()
    if a.score:
        rows = []
        if a.reviews:
            key = json.loads((a.out / "review-key.json").read_text())
        for t, arm, d in schedule:
            row = json.loads((d / "row.json").read_text())
            if row["arm"] != arm or row["trial"] != t:
                raise ValueError("Wrong trial identity")
            if a.reviews and d.name in key:
                code = key[d.name]
                if (
                    not isinstance(code, str)
                    or len(code) != 8
                    or set(code) - set("0123456789abcdef")
                ):
                    raise ValueError("Invalid audit identifier")
                dest = a.reviews / code
                for name in ("experiment.py", "report.json"):
                    if (dest / name).read_bytes() != (
                        d / str(row["attempts"]) / name
                    ).read_bytes():
                        raise ValueError("Reviewed artifacts are different")
                if (dest / "audit.json").is_file():
                    row["audit"] = json.loads((dest / "audit.json").read_text())
            if row["status"] == "running":
                raise ValueError("Wait for all trials")
            rows.append(row)
        for row, (_, _, d) in zip(rows, schedule):
            if row["status"] in ("ok", "replay_failed"):
                path = d / str(row["attempts"]) / "predictions.csv"
                if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                    raise ValueError("Frozen forecast changed")
                repeat = path.parent / "replay/predictions.csv"
                row["prediction_replay"] = (
                    repeat.is_file() and repeat.read_bytes() == path.read_bytes()
                )
                row.update(
                    m4.score(
                        a.dataset / "participant/Train.csv",
                        a.dataset / "judge/Test.csv",
                        path,
                    )
                )
        save(a.out / "results.json", rows)
        from .report import render

        (a.out / "report.html").write_text(render(rows), encoding="utf-8")
        print("Offline dashboard:", a.out / "report.html")
    if not a.run and not a.score:
        print(
            "Dataset checks passed. Add --run to use provider accounts or --score for completed runs."
        )


if __name__ == "__main__":
    main()
