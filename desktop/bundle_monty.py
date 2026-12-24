"""Build-only. Assemble the universal Monty CLI from hash-locked upstream wheels."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import zipfile

WHEELS = {
    "11_0_arm64": (
        "1b/ef/f5162238aabab7c44b19062bd44de18da8be1a610b6408a260f5fe436bb1",
        "206a7533bdb1743f6ac1d55dd608dbaca509da7d0c865a9ebc0ea3244d2ca112",
    ),
    "10_12_x86_64": (
        "95/51/a61f65ad1c775d381ca9301809606de83942d0965322b0e9cd827dc508fd",
        "ebc0d9ece29d99917a2754b48c7ba3ec746011403ab1dc2bd073527c38f8c1fd",
    ),
}
STEM = "pydantic_monty_runtime-1.7.0"


def bundle(target, license_file):
    cache = Path(__file__).resolve().parents[1] / ".runs"
    cache.mkdir(exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        slices = []
        for platform, (path, digest) in WHEELS.items():
            wheel = cache / f"{STEM}-py3-none-macosx_{platform}.whl"
            if not wheel.exists():
                with urlopen(f"https://files.pythonhosted.org/packages/{path}/{wheel.name}", timeout=60) as response:
                    data = response.read(32 * 1024 * 1024)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("Monty download hash mismatch")
                wheel.write_bytes(data)
            if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Monty wheel hash mismatch, remove {wheel} and retry")
            with zipfile.ZipFile(wheel) as archive:
                item = Path(tmp) / platform
                item.write_bytes(archive.read(f"{STEM}.data/scripts/monty"))
                license_file.write_bytes(archive.read(f"{STEM}.dist-info/licenses/LICENSE"))
                slices.append(item)
        subprocess.run(["/usr/bin/lipo", "-create", *slices, "-output", target], check=True)
        target.chmod(0o755)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime", target], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", target], check=True)
        if subprocess.check_output([target.resolve(), "--version"], text=True).strip() != "monty-runtime 1.7.0":
            raise ValueError("Unexpected Monty version")


if __name__ == "__main__":
    bundle(*map(Path, sys.argv[1:]))
