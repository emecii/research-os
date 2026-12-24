"""Create a reviewer folder separate from the key and test results."""

import argparse
import hashlib
import json
import secrets
import shutil
from pathlib import Path


def stage(root, target):
    target.mkdir(exist_ok=True, parents=True)
    key = root / "review-key.json"
    refs = json.loads(key.read_text()) if key.exists() else {}
    for path in sorted(root.glob("*/row.json")):
        row = json.loads(path.read_text())
        if row["status"] not in ("ok", "replay_failed") or path.parent.name in refs:
            continue
        run = path.parent / str(row["attempts"])
        if (
            hashlib.sha256((run / "predictions.csv").read_bytes()).hexdigest()
            != row["sha256"]
        ):
            raise ValueError("Forecast changed")
        ident = secrets.token_hex(4)
        dest = target / ident
        dest.mkdir()
        for name in ["experiment.py", "report.json"]:
            shutil.copyfile(run / name, dest / name)
        refs[path.parent.name] = ident
    key.write_text(json.dumps(refs, indent=2))
    shutil.copyfile(Path(__file__).with_name("research.md"), target / "research.md")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("target", type=Path)
    args = p.parse_args()
    stage(args.root, args.target)
