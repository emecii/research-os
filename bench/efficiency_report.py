"""Publish aggregate comparisons only. Never include provider text or study files."""

from pathlib import Path
from statistics import fmean

from .efficiency import RUNNERS, TASKS, read, summary
from .suite_report import CSS, MARK, baseline, fmt, metrics


def render(rows, extra, *, web=False):
    result = summary(rows)
    if result.get("incomplete"):
        raise ValueError("Publish only complete verified runs")
    labels = {
        "Weekly": ("26 weeks", "52 weeks"),
        "Monthly": ("36 months", "12 months"),
        "Quarterly": ("16 quarters", "4 quarters"),
    }
    transfer = {(r["problem"], r["arm"]): r for r in extra}
    if len(transfer) != 12 or len(extra) != 12:
        raise ValueError("Expected 12 transfer scores")
    style = (
        '<link rel="stylesheet" href="/bench.css">'
        if web
        else f"<style>{CSS.read_text()}</style>"
    )
    back = (
        '<a href="/bench.html">← All benchmarks</a>'
        if web
        else "<span>Offline report</span>"
    )
    sections = []
    for n in TASKS:
        group = {r["arm"]: r for r in rows if r["problem"] == n}
        ref = baseline(group.values(), "smape")
        lim = 1.08 * max([ref] + [r["smape"] for r in group.values()])
        scale = baseline(group.values(), "mase")
        lines = "".join(
            metrics(label, group[label], ref, scale, lim, i)
            for i, label in enumerate(RUNNERS.values())
        )
        table = ""
        for a in RUNNERS.values():
            r = group[a]
            e = transfer[n, a]
            table += f"""<tr><th scope="row">{a}</th><td>{fmt(r["validation_smape"], "%")}</td><td>{fmt(r["audit_smape"], "%")}</td><td>{fmt(e["smape"], "%")}</td></tr>"""
        sections.append(f"""<section class="panel"><div class="head"><div><p class="eyebrow">M4 &nbsp; / &nbsp; {n.upper()}</p><h2>Forecast the next {labels[n][0]}</h2></div>
        <div class="reference"><span><i></i> Repeat the last {labels[n][1]}</span><b>{fmt(ref, "%")} sMAPE · {fmt(scale, "mase")} MASE</b></div></div>{lines}
        <details><summary>Development, audit and transfer errors</summary>
        <p>Two development windows guide selection. Audit uses a later time window. Transfer uses 64 other series without retuning. All values are sMAPE.</p>
        <table><thead><tr><th>Workflow</th><th>Dev</th><th>Audit</th><th>Transfer</th></tr></thead><tbody>{table}</tbody></table></details></section>""")
    time = 100 * (1 - result["median_time_ratio"])
    overall = ""
    for label in ("Fast path", "Research OS", "Codex", "Claude Code"):
        record = result["arms"][label]
        other = fmean(transfer[n, label]["smape"] for n in TASKS)
        overall += f"""<tr><th scope="row">{label}</th><td>{record["median_seconds"]:.1f} s</td><td>{record["tokens"]:,}</td><td>{record["smape"]:.3f}%</td><td>{other:.3f}%</td></tr>"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Research Bench · Fast path</title>{style}</head><body>
    <header><div class="wrap nav"><div class="brand">{MARK} Research OS</div>{back}</div></header>
    <main class="wrap"><div class="intro"><div><p class="eyebrow">RESEARCH BENCH &nbsp; / &nbsp; 03</p>
    <h1>When can we stop early?</h1><p>Can two reusable forecasting methods save time while preserving the full research team's accuracy?</p></div>
    <dl><div><dt>Time saved</dt><dd>{time:.1f}%</dd></div><div><dt>Mean error change</dt><dd>{100 * (result["smape_ratio"] - 1):+.1f}%</dd></div></dl></div>
    <div class="guide"><strong>{"All targets met." if result["pass"] else "Some targets missed."}</strong> Compare median time and mean sMAPE across three panels with the full Research OS team. Lower errors are better. The vertical mark shows seasonal repetition.</div>
    <section class="panel"><div class="head"><h2>Across all three problems</h2></div>
    <table><thead><tr><th>Workflow</th><th>Median time</th><th>Total tokens</th><th>Test error</th><th>Transfer error</th></tr></thead><tbody>{overall}</tbody></table>
    <p class="guide">Errors are the average sMAPE across frequencies. Transfer tests the same methods on 192 additional series without retuning.</p></section>
    {"".join(sections)}
    <footer><h2>How to interpret this test</h2>
    <p>The fast path tries a seasonal trend and a blend of forecasts. It skips the model call if the winner cuts error by at least 5% on both development windows, with no worse scaled error or data flags. Zero tokens means local computation alone, excluding the work to build these methods.</p>
    <p>The full team tests two Codex proposals and a refinement. The native CLIs receive the same sandbox tool. Each has up to three candidates, 30 minutes and 100,000 reported tokens checked after each call. Each container gets two CPUs and 4 GiB. Actual concurrency and provider response times vary.</p>
    <p>Targets were a 50% drop in median elapsed time, at most 2% higher mean sMAPE and mean MASE, and at most 5% higher sMAPE on any panel. An individual baseline win requires lower sMAPE and no worse MASE.</p>
    <p>One run per workflow and panel, with 192 histories per panel and 64 more for transfer. All final forecasts replayed and two scorers agreed. These extended <a href="https://github.com/Mcompetitions/M4-methods">M4</a> tasks test forecasting only.</p></footer></main></body></html>"""


def export(root):
    html = render(read(root / "results.json"), read(root / "transfer.json"))
    (root / "report.html").write_text(html)


if __name__ == "__main__":
    import sys

    export(Path(sys.argv[1]))
