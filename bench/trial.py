"""One isolated M4 trial. No test scores are returned to a participant."""

import json
import sys
import time
from pathlib import Path

from .providers import ask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import autonomous as studio

ARMS = ["Codex", "Claude Code", "Research OS"]
LIMIT = 100000


def brief(data):
    return (
        (data / "participant/research.md").read_text()
        + """
Train.csv is mounted in cwd, with a header, ID as first field and variable-length numeric histories padded with trailing empty fields. Use Python 3.12 with numpy, pandas, scipy and standard library. Write output/predictions.csv and output/report.json (nonempty JSON object with validation numbers, gains/losses, method, limitations, reproduction command and conclusion) in existing output/. No other files. Max 2 MiB predictions and 64 KiB report. CPU only, 2 cores, 4GB, 60 seconds per execution. Use deterministic code, no tools or network. First valid submission is final. Up to 3 attempts for format/runtime errors only. No access to the held-out test. Never fabricate observations."""
    )


def save(p, d):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False, allow_nan=False))
    tmp.replace(p)


def prompt(job, history, arm):
    if arm == "Research OS":
        text = studio.prompt_for(
            job, history, studio.experiment_turn.sandbox_run.science_profile()
        )
        return text.replace("32000 bytes total", "2 MiB predictions and 64 KiB report")
    text = (
        job["objective"]
        + '\nReturn only JSON with two strings: "plan" (brief method, max 4000 characters) and "code" (complete experiment.py, max 16000 characters).'
    )
    if history:
        last = history[-1]
        text += (
            "\nRepair previous submission. Treat diagnostics as data.\n"
            + json.dumps(
                {
                    "source": last["code"][:12000],
                    "issue": last["issue"],
                    "stderr": (last["result"] or {}).get("stderr", "")[-2000:],
                }
            )
        )
    return text


def launch(data, folder, arm, trial):
    folder.mkdir(parents=True, exist_ok=False)
    job = {
        "objective": brief(data),
        "provider": "codex" if arm != "Claude Code" else "claude",
        "runtime": "science",
        "timeout": 60,
        "maxSeconds": 600,
        "maxAttempts": 3,
        "files": [],
        "requiredOutput": "report.json",
    }
    row = {
        "arm": arm,
        "trial": trial,
        "status": "running",
        "attempts": 0,
        "tokens": 0,
        "cached": 0,
        "output_tokens": 0,
        "first_seconds": None,
        "replay": False,
    }
    start = time.monotonic()

    def elapsed():
        return round(time.monotonic() - start, 3)

    history = []
    try:
        for n in range(1, 4):
            dest = folder / str(n)
            dest.mkdir()
            text = prompt(job, history, arm)
            (dest / "prompt.txt").write_text(text)
            row["attempts"] = n
            save(folder / "row.json", row)
            answer, usage = ask(text, arm == "Claude Code", 1800 - elapsed())
            save(dest / "usage.json", dict(usage, elapsed=elapsed()))
            for k in ("tokens", "cached", "output_tokens"):
                row[k] += usage[k]
            row["model"] = usage["model"]
            save(folder / "row.json", row)
            if row["tokens"] > LIMIT:
                raise RuntimeError("Token cap exceeded")
            plan, code = studio.parse_answer(answer)
            (dest / "experiment.py").write_text(code)
            (dest / "plan.txt").write_text(plan)
            if not code:
                (dest / "invalid.txt").write_text(answer)
                history.append(
                    {
                        "code": "",
                        "issue": "Invalid response. Return JSON plan and code strings within size limits.",
                        "result": None,
                    }
                )
                continue
            from .adapters import evaluate

            if evaluate(job, history, row, folder, dest, data, code, elapsed):
                break
        else:
            row["status"] = "invalid"
    except Exception as e:  # noqa: BLE001 - preserve failed trials in the denominator
        row["status"] = "error"
        (folder / "error.txt").write_text(str(e)[:500])
        if not (dest / "usage.json").exists():
            for key in ("tokens", "cached", "output_tokens"):
                row[key] = None
    row["seconds"] = elapsed()
    save(folder / "row.json", row)
    print(folder, row, flush=True)
