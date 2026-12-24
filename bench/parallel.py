"""Start any queued trials in a prepared ledger without repeating existing work."""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path

from . import m4
from .trial import ARMS, launch


def pending(data, out):
    protocol = json.loads((out / "protocol.json").read_text())
    if (
        hashlib.sha256((data / "participant/research.md").read_bytes()).hexdigest()
        != protocol["brief_sha256"]
    ):
        raise ValueError("Brief has changed")
    m4._read(data / "participant/Train.csv", m4.TRAIN_SHA256, True)
    m4._read(data / "judge/Test.csv", m4.TEST_SHA256)
    available = {
        f"{t}-{arm.replace(' ', '-')}": (arm, t) for t in (1, 2, 3) for arm in ARMS
    }

    def start(name):
        arm, t = available[name]
        if (out / name).exists():
            return
        try:
            launch(data, out / name, arm, t)
        except FileExistsError:
            if not (out / name).is_dir():
                raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(start, protocol["schedule"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    opts = parser.parse_args()
    pending(opts.data, opts.out)
