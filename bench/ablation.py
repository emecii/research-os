"""Optional post-hoc research cost analysis. Never used for submission choice."""

import argparse
import json
import time
from pathlib import Path

from .lab import run, save
from .suite import TASKS


def analyze(base):
    if not (base / "results.json").is_file():
        raise ValueError("Require a completed suite first")
    root = base / "posthoc"
    root.mkdir(exist_ok=False)
    findings = []
    for name in TASKS:
        folder = base / (name + "-studio")
        ledger = json.loads((folder / "team.json").read_text())
        valid = [r for r in ledger["trials"] if r["status"] == "ok"]
        initial = min(
            (r for r in valid if r["role"] != "refine"), key=lambda r: r["score"]
        )
        refine = next(r for r in valid if r["role"] == "refine")
        before = initial["role"]
        other = before if ledger["best_role"] == "refine" else "refine"
        src = (folder / other / "candidate.py").read_text()
        audit = run(base / "data" / name, root / name, src, "final", time.time() + 90)
        if not audit["ok"]:
            raise ValueError("Ablation failed")
        official = json.loads((folder / "judgement.json").read_text())["test"]
        scores = {other: audit, ledger["best_role"]: official}
        events = [
            json.loads(line)
            for line in (folder / "events.jsonl").read_text().splitlines()
        ]
        cost = next(
            e["elapsed"]
            for e in events
            if e["stage"] == "reserve" and e["roles"] == ["refine"]
        )
        findings.append(
            {
                "problem": name,
                "initial_role": before,
                "winner": ledger["best_role"],
                "initial_smape": scores[before]["smape"],
                "initial_mase": scores[before]["mase"],
                "refine_smape": scores["refine"]["smape"],
                "refine_mase": scores["refine"]["mase"],
                "refine_tokens": refine["tokens"],
                "refine_seconds": ledger["seconds"] - cost,
            }
        )
    save(root / "summary.json", findings)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    analyze(p.parse_args().base)
