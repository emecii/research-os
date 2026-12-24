"""Read the local ledger while trials run. No providers or test scores."""

import argparse
import json
from pathlib import Path


def status(out):
    schedule = json.loads((out / "protocol.json").read_text())["schedule"]
    for name in schedule:
        folder = out / name
        path = folder / "row.json"
        if not path.is_file():
            print(f"{name:20} queued")
            continue
        row = json.loads(path.read_text())
        phase = row["status"]
        step = folder / str(row["attempts"])
        if phase == "running":
            phase = "generating"
            if (step / "experiment.py").exists():
                phase = "executing"
            if (step / "replay").exists():
                phase = "replaying"
        usage = (
            row.get("tokens") or "pending"
            if phase == "generating"
            else row.get("tokens")
        )
        print(
            f"{name:20} {phase:16} attempt {row['attempts']}   tokens {usage or 'unknown'}   elapsed {row.get('seconds', '—')}"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    status(p.parse_args().out)
