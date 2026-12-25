"""Release only the public numeric fields of the two M4 extension studies."""

import argparse
import json
import math
from pathlib import Path

PROBLEMS = {
    "M4 Hourly 96h": ("Hourly", "96 hours", "24 hours", "48 hours"),
    "M4 Daily 28d": ("Daily", "28 days", "7 days", "14 days"),
}
ARMS = ("Codex", "Claude Code", "Research OS")
CSS = Path(__file__).resolve().parents[1] / "static/bench.css"
DASH = "—"
MARK = """<svg aria-hidden="true" viewBox="0 0 36 36" width="30" height="30">
<g fill="none" stroke="currentColor" stroke-width="2.3">
<ellipse cx="18" cy="18" rx="16" ry="7.5" transform="rotate(-45 18 18)"/>
<ellipse cx="18" cy="18" rx="16" ry="7.5" transform="rotate(45 18 18)"/></g>
<circle cx="18" cy="18" r="3" fill="currentColor"/></svg>"""


def number(x):
    return type(x) in (int, float) and 0 <= x < 1e16 and math.isfinite(x)


def fmt(x, unit=""):
    if not number(x):
        return DASH
    if unit == "%":
        return f"{x:.3f}%"
    if unit == "s":
        return f"{x:,.1f} s"
    if unit == "mase":
        return f"{x:.4f}"
    return f"{x:,.0f}"


def scored(row):
    return row.get("status") == "ok" and all(
        number(row.get(k)) for k in ("smape", "mase")
    )


def baseline(rows, metric):
    key = "baseline_" + metric
    values = [r[key] for r in rows if number(r.get(key))]
    if not values:
        return None
    if not all(math.isclose(values[0], other, abs_tol=1e-9) for other in values):
        raise ValueError("Conflicting reference scores for one problem")
    return values[0]


def beat(row, ref, scale):
    return (
        scored(row)
        and number(ref)
        and number(scale)
        and row["smape"] < ref
        and row["mase"] <= scale
    )


def flag(row, ref, scale):
    if not row:
        return '<span class="dim">Pending</span>'
    if not scored(row):
        return '<span class="warn">Unscored</span>'
    if beat(row, ref, scale):
        return '<span class="good">Beat baseline</span>'
    if not number(ref) or not number(scale):
        return '<span class="dim">Scored</span>'
    return '<span class="dim">No gain</span>'


def bar(value, ref, cap):
    if not number(value):
        return ""
    w = 200 * value / cap
    x = 200 * ref / cap if number(ref) else None
    line = f'<path d="M{x:.2f} 0v12"/>' if x is not None else ""
    return f"""<svg class="bar" viewBox="0 0 200 12" preserveAspectRatio="none" aria-hidden="true">
    <rect y="3" width="200" height="6" rx="3" fill="#e7efec"/>
    <rect y="3" width="{w:.2f}" height="6" rx="3" fill="currentColor"/>{line}</svg>"""


def metrics(name, row, ref, scale, cap, position):
    ok = scored(row)
    error = row["smape"] if ok else None
    replay = DASH
    if row.get("replay") is True:
        replay = "Matched"
    elif row.get("replay") is False and ok:
        replay = "Mismatch"
    issues = row.get("issues")
    warnings = len(issues) if isinstance(issues, list) else 0
    suffix = (
        f'<span class="warn">{warnings} flag{"s" if warnings != 1 else ""}</span>'
        if warnings
        else ""
    )
    return f"""<div class="arm a{position}">
    <div class="who"><h3>{name}</h3>{flag(row, ref, scale)}</div>
    <div class="primary"><span>sMAPE</span><b>{fmt(error, "%")}</b>{bar(error, ref, cap)}</div>
    <div><span>MASE</span><b>{fmt(row.get("mase") if ok else None, "mase")}</b></div>
    <div><span>Elapsed</span><b>{fmt(row.get("seconds"), "s")}</b></div>
    <div><span>Tokens</span><b>{fmt(row.get("tokens"))}</b></div>
    <div><span>Replay</span><b>{replay}</b>{suffix}</div></div>"""


def panel(key, group):
    label, horizon, season, added = PROBLEMS[key]
    ref = baseline(group.values(), "smape")
    scale = baseline(group.values(), "mase")
    cap = (
        max([ref or 0, 0.001] + [r["smape"] for r in group.values() if scored(r)])
        * 1.08
    )
    comparisons = "".join(
        metrics(arm, group.get(arm, {}), ref, scale, cap, i)
        for i, arm in enumerate(ARMS)
    )
    detail = ""
    for name in ARMS:
        r = group.get(name, {})
        detail += f'<tr><th scope="row">{name}</th><td>{fmt(r.get("attempts"))}</td><td>{fmt(r.get("validation_smape"), "%")}</td><td>{fmt(r.get("audit_smape"), "%")}</td></tr>'
    return f"""<section class="panel" aria-labelledby="{label}">
    <div class="head"><div><p class="eyebrow">M4 &nbsp; / &nbsp; {label.upper()}</p>
    <h2 id="{label}">Forecast the next {horizon}</h2></div>
    <div class="reference"><span><i></i> Repeat the last {season}</span>
    <b>{fmt(ref, "%")} sMAPE · {fmt(scale, "mase")} MASE</b></div></div>
    {comparisons}
    <details><summary>Validation and attempts</summary>
    <p>The last {added} of training data joined the original test window. Two earlier windows guided selection. The following audit window was reserved until the forecast method was locked.</p>
    <table><thead><tr><th scope="col">Runner</th><th scope="col">Attempts</th><th scope="col">Validation sMAPE</th><th scope="col">Audit sMAPE</th></tr></thead>
    <tbody>{detail}</tbody></table></details></section>"""


def render(rows, *, web=False):
    """Return a script-free report. Web mode uses the gateway's same-origin CSS policy."""
    if not isinstance(rows, list):
        raise TypeError("Expected a list of public M4 results")
    groups = {name: {} for name in PROBLEMS}
    for r in rows:
        if (
            not isinstance(r, dict)
            or r.get("arm") not in ARMS
            or r.get("problem") not in tuple(PROBLEMS)
        ):
            raise ValueError("Unknown public benchmark problem or arm")
        group = groups[r["problem"]]
        if r["arm"] in group:
            raise ValueError("Only one trial per arm and problem is supported")
        group[r["arm"]] = r
    counted = sum(scored(r) for r in rows)
    matched = sum(r.get("replay") is True for r in rows if scored(r))
    winners = sum(
        beat(r, baseline(g.values(), "smape"), baseline(g.values(), "mase"))
        for g in groups.values()
        for r in g.values()
    )
    style = (
        '<link rel="stylesheet" href="/bench.css">'
        if web
        else f"<style>{CSS.read_text(encoding='utf-8')}</style>"
    )
    brand = f'<div class="brand">{MARK} Research OS</div>'
    back = (
        '<a href="/dashboard.html">← Dashboard</a>'
        if web
        else "<span>Offline report</span>"
    )
    latest = (
        '<a href="/efficiency.html">New study · Can we stop early? →</a>' if web else ""
    )
    sections = "".join(panel(name, g) for name, g in groups.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Research Bench · M4 extended horizons</title>{style}</head>
<body><header><div class="wrap nav">{brand}{back}</div></header>
<main class="wrap"><div class="intro"><div><p class="eyebrow">BENCHMARKS &nbsp; / &nbsp; FORECASTING</p>
<h1>Research Bench</h1><p>Can three research workflows beat a seasonal forecast when the prediction window doubles?</p></div>
<dl><div><dt>Scored</dt><dd>{counted} <small>/ 6</small></dd></div>
<div><dt>Beat baseline</dt><dd>{winners}</dd></div>
<div><dt>Replayed</dt><dd>{matched}</dd></div></dl></div>
<div class="guide"><strong>Lower errors are better.</strong> The vertical mark shows the seasonal baseline. Compare bars within each problem. {latest}</div>
{sections}
<footer><h2>Reading the results</h2>
<p>Hourly covers 414 series. Daily uses a seeded sample of 256 histories. Native Codex and Claude Code call the same isolated experiment tool. Research OS runs two Codex proposals in parallel and a third refinement. Each workflow can test three methods. The lowest development sMAPE determines which method advances.</p>
<p>One run per workflow and problem. Each has 30 minutes and a shared allowance of 100,000 tokens across model calls, checked after each CLI turn. Each sandbox gets two CPUs and 4 GiB of memory. Token counts vary by provider and do not measure price.</p>
<p>sMAPE measures percentage error. MASE scales absolute error by typical seasonal changes in the training data. A win requires a lower sMAPE and a MASE no higher than the baseline, comparing unrounded values. Dashes mean unavailable measurements. Failed runs stay visible.</p>
<p>Replay checks repeatability. It cannot establish scientific validity. A flag calls for review. These public <a href="https://github.com/Mcompetitions/M4-methods" rel="noreferrer">M4 data</a> may appear in model training. These extended tasks use a different test window than the original competition. A single run cannot establish a general advantage.</p>
</footer></main></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    args.output.write_text(
        render(json.loads(args.input.read_text()), web=args.web), encoding="utf-8"
    )
