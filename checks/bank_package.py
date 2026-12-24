"""Validate private paired records and export a compact, offline Studio scoring job."""
import json
import hashlib
import os
import sys
from pathlib import Path

from bank_paired import revision, candidate, sha, MODEL_SHA
from bank_score import score


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def package(root, out):
    manifest = json.loads((out / "manifest.json").read_text())
    if manifest["elapsed"] > 1800 or manifest["model_sha256"] != MODEL_SHA or len(manifest["jobs"]) != 20:
        raise ValueError("Unexpected runtime, model or call count")
    for name, expected in manifest["inputs"].items():
        if sha(root / name) != expected:
            raise ValueError("Changed input " + name)
    ledger, prior = [], {}
    for name in manifest["jobs"]:
        path = out / (name + ".json")
        t = json.loads(path.read_text())
        row, step, arm, attempt = key = [t[k] for k in ("row", "step", "arm", "attempt")]
        if name != "-".join(map(str, key)) or candidate(t["answer"]) != t["code"]:
            raise ValueError("Bad record " + name)
        initial = json.loads((root / f"build/bank-repair/K-{row}.json").read_text())["model_events"][3*step+1]["messages"]
        if attempt == 1:
            prior[row, step, arm] = t
            expected = initial
        else:
            first = prior[row, step, arm]
            expected = revision(initial, first["answer"], first["execution"], arm)
        if t["messages"] != expected:
            raise ValueError("Prompt mismatch " + name)
        x, y = t["execution"], t["verification"]
        fields = ("prefix_ok","prefix","success","output","error","reads","reference","image","date")
        def fingerprint(run):
            return digest({k:run[k] for k in fields})
        ledger.append(dict(row=row, step=step, arm=arm, attempt=attempt, prefix_ok=x["prefix_ok"],
            matched=t["matched"] and fingerprint(x)==fingerprint(y), generated=t["usage"]["completion_tokens"],
            reads=x["reads"], success=x["success"], error=x["error"], review="",
            candidate_sha256=hashlib.sha256(t["code"].encode()).hexdigest(), prompt_sha256=digest(expected),
            record_sha256=sha(path), execution_sha256=fingerprint(x), replay_sha256=fingerprint(y)))
    _, summary = score(ledger)
    print(summary)
    job = dict(name="Bank · K vs K+V · Development verification", entrypoint="experiment.py", timeout=20,
               files=[dict(name="experiment.py", content=Path(__file__).with_name("bank_score.py").read_text()),
                      dict(name="ledger.json", content=json.dumps(ledger, sort_keys=True))])
    (out / "Bank-check.json").write_text(json.dumps(job, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    package(*map(Path, sys.argv[1:]))
