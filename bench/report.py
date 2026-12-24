"""Render an offline M4 comparison. Usage: python bench/report.py results.json report.html"""

import argparse
import json
import math
from html import escape
from pathlib import Path
from statistics import median

ARMS = ("Codex", "Claude Code", "Research OS")
UNKNOWN = "—"


def measured(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def fmt(value, key="count"):
    if not measured(value):
        return UNKNOWN
    if key.endswith("seconds"):
        return f"{value:,.1f} s"
    if key == "smape":
        return f"{value:.3f}%"
    if key == "mase":
        return f"{value:.4f}"
    return f"{value:,}"


def text(value):
    return escape(str(value)) if value is not None else UNKNOWN


def scored(row):
    return row.get("status") in ("ok", "replay_failed") and all(
        measured(row.get(k)) for k in ("smape", "mase")
    )


def baseline(rows, key):
    values = {
        r.get("baseline_" + key) for r in rows if measured(r.get("baseline_" + key))
    }
    if len(values) > 1:
        raise ValueError(f"Inconsistent M4 baseline for {key}")
    return next(iter(values), None)


def chart(rows, key, title, subtitle, reference=None):
    entries = []
    for number, arm in enumerate(ARMS):
        group = [r for r in rows if r.get("arm") == arm]
        vals = [
            r[key]
            for r in group
            if measured(r.get(key)) and (key != "smape" or scored(r))
        ]
        entries.append(
            (arm, median(vals) if vals else None, len(vals), len(group), number)
        )
    if reference is not None:
        entries.append(("Repeat last day", reference, None, None, 3))
    scale = max([v for _, v, *_ in entries if v] or [1])
    bars = []
    for name, value, n, total, number in entries:
        coverage = f" <small>({n}/{total})</small>" if total and n != total else ""
        width = 100 * value / scale if value is not None else 0
        bars.append(
            f'<div class="row"><span>{name}{coverage}</span><b>{fmt(value, key)}</b></div>'
            f'<div class="track"><i class="c{number}" style="width:{width:.3f}%"></i></div>'
        )
    return f"<article><h3>{title}</h3><p>{subtitle}</p>{''.join(bars)}</article>"


def summary(rows, ref, scale):
    output = []
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        valid = [r for r in group if scored(r)]
        replay = sum(r.get("replay") is True for r in valid)
        wins = (
            UNKNOWN
            if None in (ref, scale) or not valid
            else sum(r["smape"] < ref and r["mase"] <= scale for r in valid)
        )
        mase = fmt(median(r["mase"] for r in valid), "mase") if valid else UNKNOWN
        output.append(
            f'<tr><th scope="row">{arm}</th><td>{len(group)}</td><td>{len(valid)}</td>'
            f"<td>{replay}</td><td>{wins}</td><td>{mase}</td></tr>"
        )
    return "".join(output)


def trial(r):
    state = r.get("status")
    label = (
        "Scored"
        if scored(r)
        else "Missing scores"
        if state == "ok"
        else text(state or "Unresolved")
    )
    replay = "Matched" if r.get("replay") is True else UNKNOWN
    if state == "replay_failed":
        replay = "Forecast only" if r.get("prediction_replay") else "Failed"
    elif r.get("replay") is False and measured(r.get("first_seconds")):
        replay = "Unconfirmed"
    items = [
        ("sMAPE", "smape"),
        ("MASE", "mase"),
        ("Series won", "wins"),
        ("First valid", "first_seconds"),
        ("Elapsed", "seconds"),
        ("Sandbox", "sandbox_seconds"),
        ("Total tokens", "tokens"),
        ("Cached", "cached"),
        ("Output", "output_tokens"),
    ]
    fields = "".join(
        f"<div><dt>{name}</dt><dd>{fmt(r.get(k), k)}</dd></div>" for name, k in items
    )
    flag = "ok" if scored(r) and r.get("replay") is True else "warn"
    review = r.get("audit", {})
    warning = ""
    if r.get("zero_count") == 414 * 48:
        warning = "<p><b>Check inputs.</b> All 19,872 predictions are zero.</p>"
    elif r.get("baseline_copies") == 414:
        warning = "<p><b>Baseline reproduced.</b> Every prediction equals daily repetition.</p>"
    note = (
        f"<p><b>Blind review</b> {text(review['note'])}</p>"
        if review.get("note")
        else ""
    )
    return f"""<article class="trial">
    <div class="row"><h3>{text(r["arm"])} · {text(r.get("trial"))}</h3><strong class="{flag}">{label}</strong></div>
    <p>{text(r.get("model"))}</p><dl>{fields}</dl>
    <div class="row foot"><span>Attempts <b>{fmt(r.get("attempts"))}</b></span><span>Replay <b>{replay}</b></span></div>
    {warning}{note}</article>"""


def render(rows):
    if not isinstance(rows, list) or any(
        not isinstance(r, dict) or r.get("arm") not in ARMS for r in rows
    ):
        raise ValueError("Expected a list of Codex, Claude Code or Research OS trials")
    ref, scale = baseline(rows, "smape"), baseline(rows, "mase")
    rows = sorted(rows, key=lambda r: (r.get("trial") or 0, ARMS.index(r["arm"])))
    charts = (
        chart(rows, "smape", "Forecast error", "Median sMAPE · scored runs", ref)
        + chart(rows, "seconds", "Elapsed time", "Median seconds · all runs")
        + chart(rows, "tokens", "Token use", "Median metered tokens · all runs")
    )
    trials = "".join(trial(r) for r in rows) or "<p>No runs recorded yet.</p>"
    n = sum(map(scored, rows))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Research Bench · M4 Hourly</title><style>{CSS}</style></head>
<body><header><div class="wrap">
<div class="brand"><svg aria-hidden="true" viewBox="0 0 36 36" width="32" height="32" fill="none" stroke="currentColor" stroke-width="2">
<ellipse cx="18" cy="18" rx="17" ry="7" transform="rotate(45 18 18)"/><ellipse cx="18" cy="18" rx="17" ry="7" transform="rotate(-45 18 18)"/>
<circle cx="18" cy="18" r="2" fill="currentColor"/></svg> Research Bench <span>02 / M4 Hourly</span></div>
<h1>Forecasting the next 48 hours</h1>
<p>414 hourly series · 19,872 predictions per run</p>
<div class="counts"><b>{n} of {len(rows)} scored</b><span>{len(rows) - n} unscored</span>
<span>{sum(r.get("replay") is True for r in rows if scored(r))} scored with matching replay</span></div>
</div></header>
<main class="wrap"><h2>Accuracy and cost</h2>
<p>Lower is better on each chart. Bars start at zero. Counts in parentheses show partial coverage.</p>
<section class="grid">{charts}</section>
<h2>Reliability</h2>
<p>A forecast beats daily repetition when sMAPE is lower than {fmt(ref, "smape")} and MASE is at most {fmt(scale, "mase")}. Comparisons use unrounded scores.</p>
<div class="table"><table><thead><tr><th>Runner</th><th>Runs</th><th>Scored</th><th>Matched replay</th><th>Beat baseline</th><th>Median MASE</th></tr></thead>
<tbody>{summary(rows, ref, scale)}</tbody></table></div>
<h2>Trial records</h2>
<p>First valid measures time to a valid submission. Elapsed includes replay on completed runs. Sandbox time includes every execution and replay. Series won counts individual sMAPE improvements over daily repetition, out of 414. A dash marks unavailable data.</p>
<section class="grid">{trials}</section>
<footer><h2>How to read these results</h2>
<p><b>Shared limits.</b> Each trial allows 30 minutes, up to three attempts and a 100,000-token budget checked after each model call. A final call can exceed the cap. Each sandbox execution gets up to 60 seconds, two CPUs and 4 GB of memory. Concurrent trials share the host and may contend for resources.</p>
<p><b>Comparison.</b> All models return code without interactive tools. A common sandbox executes it. Research OS uses Codex. The Research OS arm uses Studio’s experiment prompt and repair context with a large-file adapter. Direct Codex uses a plain prompt. Shared execution and replay controls apply to all arms. Claude Code also changes the underlying model. Total tokens include cache reads and output. Provider token counts do not imply equal price or work.</p>
<p><b>Quality.</b> sMAPE measures symmetric percentage error. MASE scales absolute error by historical daily changes. Quality includes all valid frozen forecasts. Full replay also requires identical reports and logs. Forecast only means predictions matched but the full replay failed. Time and token medians retain recorded failures. Missing measurements are excluded, never treated as zero.</p>
<p><b>Limits.</b> A replay confirms repeatability only. The first valid submission is frozen. Repairs address format or execution errors only, so this test cannot measure open-ended research iteration. These numbers cannot establish scientific validity, absence of data leakage or human effort saved. M4 is public and may appear in model training. This local comparison uses one forecasting task and does not count as an official competition score.</p>
</footer></main></body></html>"""


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f5f7f5;color:#173332;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.wrap{width:min(1120px,92%);margin:auto}header{background:#113736;color:white;padding:29px 0 35px}
.brand,.counts,.row{display:flex;align-items:center;gap:10px}.brand{font-size:18px;font-weight:650;color:#bcf4dc}
.brand span{margin-left:auto;letter-spacing:.08em;text-transform:uppercase;font-size:12px}
h1,h2,h3,p,dl,dd{margin:0}h1,h2,h3{line-height:1.2;letter-spacing:-.03em}
h1{font-size:clamp(32px,4.3vw,54px);margin:32px 0 9px}h2{font-size:26px;margin:38px 0 6px}h3{font-size:18px}
p,small,dt{color:#526964}header p{font-size:17px;color:#cde5dd}.counts{margin-top:24px;gap:10px 24px;flex-wrap:wrap}.counts b{color:#b3f5d8}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-top:18px}
article,.table{border:1px solid #d6e1dc;background:white;border-radius:15px}
article{padding:20px}article p{margin:5px 0 22px;font-size:14px}
.row{justify-content:space-between;font-size:14px}.track{height:7px;margin:6px 0 15px;background:#e9efec;border-radius:5px}
.track:last-child{margin-bottom:0}i{height:100%;display:block;border-radius:5px}
.c0{background:#4066a6}.c1{background:#ad552b}.c2{background:#0b7964}.c3{background:#798886}
.table{margin-top:18px;overflow:hidden}table{border-collapse:collapse;width:100%;text-align:right}td,th{padding:14px 18px}th:first-child{text-align:left}
thead{background:#e9f0eb;font-size:14px}tbody tr+tr{border-top:1px solid #dce7e1}
strong{border-radius:6px;padding:4px 7px;font-size:12px;max-width:50%}.ok{color:#116044;background:#def4e8}.warn{color:#854518;background:#fff0d9}
.trial{display:flex;flex-direction:column}.trial p{margin-bottom:auto}dl{margin:18px 0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px 6px}
dt{font-size:12px}dd{font-weight:600}.foot{border-top:1px solid #dae5df;padding-top:12px}
footer{margin:40px 0;padding-top:5px;border-top:1px solid #cfdfd6}footer p{margin:14px 0;max-width:92ch}footer b{color:#173332}
@media(max-width:920px){.grid{grid-template-columns:1fr}.trial dl{grid-template-columns:repeat(3,1fr)}td,th{padding:12px 8px}}
@media(max-width:630px){.brand span{font-size:10px}.brand{font-size:15px}.counts{gap:8px 16px;font-size:14px}
table,tbody,tr{display:block}thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
tr{padding:10px 16px}td,th{display:flex;justify-content:space-between;padding:4px 0}
td:before{color:#526964}td:nth-child(2):before{content:"Runs"}td:nth-child(3):before{content:"Scored"}
td:nth-child(4):before{content:"Matched replay"}td:nth-child(5):before{content:"Beat baseline"}td:nth-child(6):before{content:"Median MASE"}}
@media print{header,body{background:white;color:black}.brand,header p,.counts b{color:black}article,tr,footer{break-inside:avoid}.grid{grid-template-columns:repeat(3,minmax(0,1fr))}article{padding:10px}}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    args.report.write_text(
        render(json.loads(args.results.read_text(encoding="utf-8"))), encoding="utf-8"
    )
