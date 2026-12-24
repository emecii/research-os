"""Shared M4 laboratory. Only prefixes enter generated code containers."""

import json
import time

from .execute import execute
from .verification import sanity, verify


def save(p, d):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2, allow_nan=False))
    tmp.replace(p)


def brief(data):
    info = json.loads((data / "info.json").read_text())
    return f"""Find an accurate robust forecasting rule for {info["n"]} M4 {info["name"]} series, predicting {info["h"]} steps ahead. Seasonal baseline period {info["season"]}. History lengths {info["minimum"]} to {info["max"]}. Minimize mean series sMAPE, monitor MASE. Use only past data. The lab runs your Python function forecast(y, h, season) for each series. y is a 1D NumPy array in time order. Return exactly h finite predictions. np already imported. Python 3.12 numpy/pandas/scipy, no sklearn. No filesystem, external tools, network, manual ID rules or subprocesses. Deterministic and CPU-efficient, max 60s per whole panel. Use concise Python under 6000 characters. The lab scores two rolling development windows, automatically locks lowest mean sMAPE then independently audits the next window and final unseen horizon. No access to those targets. Aim to beat seasonal repetition and investigate failure modes. Budget per arm 30 minutes, 100000 reported tokens, at most three candidates."""


def script(code, h, s):
    return (
        "import numpy as np\n"
        + code
        + f"""
import csv,json
with open("Train.csv") as fi, open("output/predictions.csv","w",newline="") as fo:
 r=csv.reader(fi);next(r);w=csv.writer(fo);w.writerow(["id",*range({h})])
 for k,*values in r:
  y=np.asarray([float(x) for x in values if x!=""])
  p=np.asarray(forecast(y,{h},{s}),dtype=float)
  assert p.shape==({h},) and np.isfinite(p).all()
  w.writerow([k,*p])
with open("output/report.json","w") as f:json.dump({{"horizon":{h},"season":{s}}},f)
"""
    )


def run(data, dest, code, part, deadline, judge=True):
    info = json.loads((data / "info.json").read_text())
    h, s = info["h"], info["season"]
    dest.mkdir(parents=True, exist_ok=False)
    train = data / (part + ".csv")
    pred = dest / "predictions.csv"
    left = int(deadline - time.time())
    if left < 1:
        raise TimeoutError
    receipt = execute(script(code, h, s), train, dest, min(left, 60))
    save(dest / "receipt.json", receipt)
    if not receipt["ok"]:
        return {"ok": False, "feedback": receipt["feedback"][-650:]}
    v = sanity(train, pred, s, h)
    if v["ok"] and judge:
        v = verify(train, data / (part + "-target.csv"), pred, s)
    save(dest / "verification.json", v)
    return v


def evaluate(data, dest, code, deadline):
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "candidate.py").write_text(code)
    if not 1 <= len(code) <= 6000:
        return None, "Source must fit in 6000 characters"
    scores = []
    details = []
    for part in ("early", "dev"):
        v = run(data, dest / part, code, part, deadline)
        if not v["ok"]:
            return None, v["feedback"][-650:]
        scores.append(v["smape"])
        details.append(
            {
                k: v[k]
                for k in (
                    "smape",
                    "mase",
                    "baseline_smape",
                    "baseline_mase",
                    "wins",
                    "flags",
                )
            }
        )
    f = {"score": sum(scores) / 2, "folds": details}
    save(dest / "validation.json", f)
    return f["score"], json.dumps(f)
