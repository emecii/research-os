"""Verify the frozen Bank candidate ledger. This file also runs in Studio Docker."""
import csv
import json
import hashlib
from pathlib import Path

STATES = [(6,2),(101,1),(6,3),(101,2),(101,3)]
ARMS = ("K","K+V")


def score(records):
    expected={(r,s,a,n) for r,s in STATES for a in ARMS for n in (1,2)}
    by_key={}
    rows=[]
    for t in records:
        key=(t["row"],t["step"],t["arm"],t["attempt"])
        if key not in expected or key in by_key:
            raise ValueError("Unexpected or repeated arm, state or attempt")
        r,s,a,n=key
        by_key[key]=t
        if not t["prefix_ok"] or not t["matched"] or t["execution_sha256"] != t["replay_sha256"]:
            raise ValueError("Execution or replay did not match")
        if not 0<=t["generated"]<=2048:
            raise ValueError("Output token ceiling exceeded")
        path="dataset/Bank/telemetry/"+("2021_03_06/metric/metric_container.csv" if r==6 else "2021_03_24/metric/metric_app.csv")
        right_day=t["reads"]==[path]
        if not t["success"]:
            outcome="execution error"
        elif not right_day:
            outcome="wrong or unverified date"
        elif t["review"] in ("verified operation","operation not established"):
            outcome=t["review"]
        else:
            raise ValueError("Successful correct-date run needs an operation review")
        rows.append(dict(row=r,step=s,arm=a,attempt=n,exit_ok=t["success"],correct_read=right_day,
                         repaired=outcome=="verified operation",outcome=outcome,error=t["error"].split(":")[0][:64],
                         generated=t["generated"],candidate_sha256=t["candidate_sha256"]))
    if set(by_key)!=expected:
        raise ValueError("Incomplete paired panel")
    summaries={}
    for r,s in STATES:
        x,y=(by_key[r,s,a,1] for a in ARMS)
        if x["prompt_sha256"]!=y["prompt_sha256"]:
            raise ValueError("First prompt mismatch")
    for a in ARMS:
        arm=[x for x in rows if x["arm"]==a]
        def states(field,attempt=None):
            return len({(x['row'],x['step']) for x in arm if x[field] and (not attempt or x['attempt']==attempt)})
        summaries[a]=dict(first=states('repaired',1),revised=states('repaired',2),within=states('repaired'),
            clean_exits=sum(x["exit_ok"] for x in arm),correct_reads=sum(x["correct_read"] for x in arm),
            generated=sum(x["generated"] for x in arm))
    return rows,summaries


if __name__=="__main__":
    records=json.loads(Path("ledger.json").read_text())
    rows,summary=score(records)
    with Path("output/candidates.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    Path("output/summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
    print("Bank development · 5 saved failures across 2 incidents")
    for a,v in summary.items():
        print(f"{a}   {v['first']}/5 first try · {v['within']}/5 repaired within budget · {v['clean_exits']}/10 clean exits")
    print(f"{len(rows)}/{len(rows)} candidate executions matched their reruns. No held-out data.")
    print("This replay checks the recorded evidence and scoring. It does not rerun the model.")
