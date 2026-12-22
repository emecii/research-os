"""Export an accepted review with its evidence, optionally to a private GitHub repo."""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from worker import api, board_url


def snapshot(url, task_id):
    task = next((row for row in api(url) if row["id"] == task_id), None)
    if not task or task["status"] != "accepted":
        raise ValueError("Select an accepted task")
    root = f"/{task_id}/files"
    files = api(url, root)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for file in files:
            raw = base64.b64decode(
                api(url, f"{root}/{file['id']}")["content"], validate=True
            )
            if hashlib.sha256(raw).hexdigest() != file["sha256"]:
                raise ValueError("Evidence digest mismatch. Export cancelled.")
            # Never interpret a contributor's file name as a path.
            file["path"] = f"files/{int(file['id'])}.bin"
            archive.writestr(zipfile.ZipInfo(file["path"]), raw)
        record = {"version": 1, "task": task, "files": files}
        archive.writestr(
            zipfile.ZipInfo("manifest.json"),
            json.dumps(record, indent=2, sort_keys=True),
        )
    return out.getvalue()


def gh(endpoint, body=None):
    cmd = ["gh", "api", "--hostname", "github.com", endpoint]
    if body:
        cmd.extend(["--method", "PUT", "--input", "-"])
    env = {k: v for k, v in os.environ.items() if k != "RESEARCH_OS_TOKEN"}
    return json.loads(
        subprocess.check_output(
            cmd, input=json.dumps(body).encode() if body else None, env=env, timeout=90
        )
    )


def publish(repo, blob):
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo) or repo.split("/")[
        1
    ] in (".", ".."):
        raise ValueError("Use owner/repo")
    base = f"repos/{repo}"
    info = gh(base)
    if info.get("visibility") != "private" or info["full_name"].lower() != repo.lower():
        raise ValueError("The destination must be the named private repository")
    digest = hashlib.sha256(blob).hexdigest()
    path = f"research-os/{digest}.zip"
    # Omitting sha makes this create-only. A retry checks the exact remote blob.
    try:
        result = gh(
            f"{base}/contents/{path}",
            {
                "message": f"Archive reviewed evidence {digest[:12]}",
                "content": base64.b64encode(blob).decode("ascii"),
            },
        )
        record = result["content"]
    except subprocess.CalledProcessError:
        record = gh(f"{base}/contents/{path}")
    expected = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
    if record.get("sha") != expected:
        raise ValueError("GitHub blob verification failed")
    return record["html_url"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("task_id", type=int)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--publish-private", metavar="OWNER/REPO")
    args = cli.parse_args()
    os.umask(0o077)
    blob = snapshot(board_url(), args.task_id)
    with args.output.open("xb") as output:
        output.write(blob)
    print("Saved", args.output, "SHA-256", hashlib.sha256(blob).hexdigest())
    if args.publish_private:
        print(publish(args.publish_private, blob))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
