import hashlib

from .execute import execute
from .m4 import _read
from .trial import save, studio


def evaluate(job, history, row, folder, dest, data, code, elapsed):
    def run(where):
        left = int(1800 - elapsed())
        if left < 1:
            raise TimeoutError("Trial deadline")
        r = execute(code, data / "participant/Train.csv", where, timeout=min(60, left))
        save(where / "sandbox.json", r)
        row["sandbox_seconds"] = round(row.get("sandbox_seconds", 0) + r["seconds"], 4)
        files = []
        if r["ok"]:
            try:
                _read(where / "predictions.csv")
                for name in ("report.json", "predictions.csv"):
                    content = (where / name).read_text()
                    files.append(
                        {
                            "name": name,
                            "content": content,
                            "sha256": hashlib.sha256(
                                (where / name).read_bytes()
                            ).hexdigest(),
                        }
                    )
            except ValueError as e:
                r.update(ok=False, feedback=str(e))
        return {
            "files": files,
            "exit_code": 0 if r["ok"] else 1,
            "stderr": r["feedback"] if not r["ok"] else "",
            "stdout": r["feedback"] if r["ok"] else "",
            "image_id": r.get("image_id"),
            "runtime": "science",
            "image_digest": r.get("image_id"),
            "platform": "docker",
            "entrypoint": "experiment.py",
            "timeout": 60,
            "input_sha256": hashlib.sha256(
                code.encode() + (data / "participant/Train.csv").read_bytes()
            ).hexdigest(),
        }

    first = run(dest)
    issue, _ = studio.assess(job, first)
    history.append({"issue": issue, "result": first, "code": code})
    if issue:
        return False
    row["first_seconds"] = elapsed()
    row["sha256"] = first["files"][1]["sha256"]
    replay = dest / "replay"
    replay.mkdir()
    second = run(replay)
    row["replay"] = studio.same(first, second)
    row["status"] = "ok" if row["replay"] else "replay_failed"
    if elapsed() > 1800:
        row["status"] = "timeout"
    return True
