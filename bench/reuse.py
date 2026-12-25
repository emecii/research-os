"""Replay the balanced policy using only recorded development proposals.
This counterfactual never calls a model and cannot estimate live provider latency.
"""

import argparse
from pathlib import Path

from .efficiency import TASKS
from .lab import save
from .routing import stop
from .suite import read
from .team import run_team


def backtest(base):
    outcomes = []
    for task in TASKS:
        folder = base / (task + "-studio")

        def propose(role, feedback, limit, left, folder=folder):
            return role, read(folder / (role + ".json"))

        def validate(role, left, folder=folder):
            path = folder / role / "validation.json"
            if not path.exists():
                return None, "Invalid submission"
            return read(path)["score"], path.read_text()

        replay = run_team(propose, validate, stop_if=stop)
        winner = replay["best_role"]
        prior = read(base / "transfer" / task / "refinement.json")
        if winner not in (prior["before"], prior["selected"]):
            raise ValueError("Unmeasured candidate")
        key = "before" if winner == prior["before"] else "after"
        outcomes.append(
            {
                "task": task,
                "selected": winner,
                "modeled_tokens": replay["tokens"],
                "smape": prior[key + "_smape"],
                "mase": prior[key + "_mase"],
            }
        )
    save(base / "balanced-replay.json", outcomes)
    return outcomes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(backtest(parser.parse_args().root))
