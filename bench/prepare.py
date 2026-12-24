"""Stage the archived public M4 Hourly data without using a provider."""

import argparse
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

from . import m4


def prepare(dest):
    dest = Path(dest).resolve()
    if dest.exists():
        raise FileExistsError("Choose an unused destination")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "dataset"
        for split, folder, digest in [
            ("Train", "participant", m4.TRAIN_SHA256),
            ("Test", "judge", m4.TEST_SHA256),
        ]:
            directory = stage / folder
            directory.mkdir(parents=True)
            path = directory / (split + ".csv")
            url = f"https://raw.githubusercontent.com/Mcompetitions/M4-methods/master/Dataset/{split}/Hourly-{split.lower()}.csv"
            with urlopen(url, timeout=30) as source:
                path.write_bytes(source.read(4_000_001))
            m4._read(path, digest, split == "Train")
        shutil.copyfile(
            Path(__file__).with_name("research.md"), stage / "participant/research.md"
        )
        stage.rename(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    prepare(p.parse_args().destination)
