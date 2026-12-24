"""Opt-in scientific Docker environment. Only install reviewed wheel hashes.

python3 scripts/setup_science.py [--extra additional-lock.json]
The additional lock maps each extra distribution to {"version":"...","sha256":"..."}.
Include transitive dependencies. Only published PyPI wheels are accepted. The
download step runs on the host. Unpacking, installation and validation run in
an isolated, networkless container. Jobs cannot invoke this provisioning step.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sandbox_run import IMAGE, SCIENCE_FILE

# CPython 3.12 manylinux wheels for Docker on Apple silicon or x86_64.
LOCK = {
    "numpy": (
        "2.2.6",
        "f2618db89be1b4e05f7a1a847a9c1c0abd63e63a1607d892dd54668dd92faf87",
        "fd83c01228a688733f1ded5201c678f0c53ecc1006ffbc404db9f7a899ac6249",
    ),
    "scipy": (
        "1.15.3",
        "c05045d8b9bfd807ee1b9f38761993297b10b245f012b11b13b91ba8945f7e45",
        "271e3713e645149ea5ea3e97b57fdab61ce61333f97cfae392c28ba786f9bb49",
    ),
    "pandas": (
        "2.2.3",
        "5de54125a92bb4d1c051c0659e6fcb75256bf799a732a87184e5ea503965bce3",
        "fffb8ae78d8af97f849404f21411c95062db1496aeb3e56f146f0355c9989319",
    ),
    "python-dateutil": (
        "2.9.0.post0",
        "a8b2bc7bffae282281c8140a97d3aa9c14da0b136dfe83f850eea9a5f7470427",
    ),
    "six": (
        "1.17.0",
        "4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274",
    ),
    "pytz": (
        "2025.2",
        "5ddf76296dd8c44c26eb8f4b6f35488f3ccbf6fbbd7adee0b7262d43f0ec2f00",
    ),
    "tzdata": (
        "2025.2",
        "1a403fada01ff9221ca8044d701868fa132215d84beb92242d9acd2147f667a8",
    ),
}


def requirements(arch, extras):
    if (
        arch not in ("amd64", "arm64")
        or not isinstance(extras, dict)
        or len(extras) + len(LOCK) > 64
    ):
        raise ValueError("Expected amd64 or arm64 and at most 64 locked wheels")
    result = {k: (v[0], v[-1 if arch == "amd64" else 1]) for k, v in LOCK.items()}
    for name, item in extras.items():
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", name)
            or name in result
            or not isinstance(item, dict)
            or set(item) != {"version", "sha256"}
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+!-]{0,79}", item["version"])
            or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
        ):
            raise ValueError(
                "Expected additional pinned wheels with normalized distribution names"
            )
        result[name] = (item["version"], item["sha256"])
    return result


def download(dest, name, version, digest):
    with urllib.request.urlopen(
        f"https://pypi.org/pypi/{name}/{version}/json", timeout=30
    ) as response:
        files = json.load(response)["urls"]
    f = next((item for item in files if item["digests"]["sha256"] == digest), None)
    if (
        not f
        or not re.fullmatch(r"[a-zA-Z0-9_.+!-]+\.whl", f["filename"])
        or not f["url"].startswith("https://files.pythonhosted.org/")
    ):
        raise ValueError(f"No matching pinned PyPI wheel for {name}")
    with urllib.request.urlopen(f["url"], timeout=60) as response:
        raw = response.read(256 * 1024 * 1024 + 1)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Wheel digest mismatch for {name}")
    (dest / f["filename"]).write_bytes(raw)


def install(extra):
    endpoint = (
        os.environ.get("DOCKER_HOST")
        or subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True,
            timeout=8,
        ).strip()
    )
    if not endpoint.startswith("unix:///"):
        raise ValueError("Only a local Docker Unix socket is supported")
    with tempfile.TemporaryDirectory() as tmp:

        def docker(*args, timeout=120):
            return subprocess.check_output(
                ["docker", "--host", endpoint, "--config", tmp, *args],
                text=True,
                timeout=timeout,
            ).strip()

        arch = docker("image", "inspect", "--format", "{{.Architecture}}", IMAGE)
        lock = requirements(arch, extra)
        wheels = Path(tmp) / "wheels"
        wheels.mkdir()
        # Docker cp preserves the host directory owner. Allow unlinking the staged wheels
        # under dropped capabilities. The outer private temp directory remains 0700.
        wheels.chmod(0o777)
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            jobs = [pool.submit(download, wheels, k, *v) for k, v in lock.items()]
            for job in jobs:
                job.result()
        (wheels / "requirements.txt").write_text(
            "".join(f"{n}=={v} --hash=sha256:{h}\n" for n, (v, h) in lock.items())
        )
        script = """set -eu
python -I -m pip --isolated install --root-user-action=ignore --no-cache-dir --disable-pip-version-check --no-index --only-binary=:all: --find-links=/wheels --require-hashes --no-deps -r /wheels/requirements.txt
python -I -m pip --isolated check
OPENBLAS_NUM_THREADS=1 python -I -c 'import numpy, pandas, scipy.stats'
rm -rf /wheels
"""
        cid = docker(
            "create",
            "--network=none",
            "--pull=never",
            "--cap-drop=ALL",
            "--cpus=1",
            "--pids-limit=32",
            "--memory=1024m",
            "--memory-swap=1024m",
            "--security-opt=no-new-privileges:true",
            IMAGE,
            "sh",
            "-c",
            script,
        )
        try:
            docker("cp", str(wheels), cid + ":/wheels")
            docker("start", "-a", cid)
            if docker("inspect", "--format", "{{.State.ExitCode}}", cid) != "0":
                raise RuntimeError("Scientific package checks failed")
            image = docker("commit", "--change", 'CMD ["python"]', cid)
            if (
                not re.fullmatch("sha256:[0-9a-f]{64}", image)
                or docker("image", "inspect", "--format", "{{.Id}}", image) != image
            ):
                raise RuntimeError("Docker image identity changed")
            # Protect the active build from a dangling-image cleanup. Execution
            # still uses only the immutable image ID, never this local tag.
            docker("tag", image, "research-os-science:" + image[7:19])
        finally:
            docker("rm", "-f", cid)
    profile = {
        "base": IMAGE,
        "image_id": image,
        "packages": {k: v for k, (v, h) in lock.items()},
        "wheels": {k: h for k, (v, h) in lock.items()},
    }
    SCIENCE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=SCIENCE_FILE.parent, delete=False
    ) as f:
        json.dump(profile, f, indent=2, sort_keys=True)
    os.replace(f.name, SCIENCE_FILE)
    print("Scientific profile ready", image, profile["packages"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--extra", type=Path, help="JSON lock file of reviewed additional PyPI wheels"
    )
    args = parser.parse_args()
    install(json.loads(args.extra.read_text()) if args.extra else {})
