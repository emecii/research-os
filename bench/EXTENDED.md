# Research Bench • Extended forecasting

[Cloud results](https://107.170.16.15/bench.html) · [Frozen measurements](reference.json) · [Original 48-hour pilot](README.md)

Research Bench runs on a researcher's machine. The dashboard contains a static release of public benchmark measurements. Provider accounts, experiment code, raw conversations and private lab records remain outside the published page.

## Findings from December 24, 2026

Research OS achieved the lowest mean symmetric percentage error on both tasks. Direct Codex finished first both times. Daily prediction was nearly tied between Research OS and Claude Code. The team did not consistently save time or tokens.

| Horizon | Workflow | Seconds through replay | Reported tokens | sMAPE | MASE | Series beating repetition |
|---|---|---:|---:|---:|---:|---:|
| 96 hours | Codex | 87.6 | 89,109 | 10.059% | 1.056 | 319/414 |
| 96 hours | Claude Code | 115.3 | 39,591 | 11.320% | 2.169 | 201/414 |
| 96 hours | Research OS | 179.3 | 44,440 | 9.330% | 0.961 | 339/414 |
| 28 days | Codex | 54.2 | 58,037 | 3.857% | 1.748 | 180/256 |
| 28 days | Claude Code | 68.0 | 28,533 | 3.698% | 1.687 | 187/256 |
| 28 days | Research OS | 184.2 | 43,669 | 3.692% | 1.681 | 181/256 |

Seasonal repetition scored 16.085% and 1.648 hourly, 4.317% and 1.980 daily. Five of six runs beat both measures. Claude improved hourly sMAPE but increased MASE. All six frozen forecast files replayed exactly. The two independent calculations agreed on all four numeric metrics to a tolerance of 1e-10. The public data and single run per condition limit generalization. These are time series problems from one collection. They do not measure human coordination or the rate of scientific discovery.

**A practical next step is an early stopping experiment.** In a separate analysis after the scores were frozen, the best initial hourly proposal achieved 9.344% sMAPE and 0.943 MASE. Refinement used 16,509 tokens and 56 seconds for a 0.015 percentage point sMAPE improvement and worse MASE. Daily refinement used 16,111 tokens and 49 seconds. It lost development selection, so the original proposal stood. A retrospective score of that rejected method was 3.686% with slightly worse MASE. No official selection was changed. Stop-or-continue decisions must use development data only.

## What runs

- **M32** checks identifiers, shape, finite predictions, missing observations, scale and exact baseline copies. Suspicious outcomes stay visible.
- **M33** reconstructs time boundaries from checksum-pinned official sources and scores each locked forecast with separate floating-point and decimal implementations. The judge refuses inconsistent scores.
- **M34** uses results from two development windows to refine competing methods. The smallest mean development sMAPE wins. Neither the audit nor final error can influence selection.
- **M35** launches two independent Codex workers, pools unused token allowances and gives a third worker the prior code and bounded diagnostic feedback. One budget governs all three calls. Over-budget candidates are excluded. The team is local. Each sandbox can use two CPUs and 4 GiB. Parallel sandboxes can use more resources in aggregate.
- **M36** records the release scores, tests the dashboard against its snapshot in CI and compares later batches to the same reference. Re-running providers requires an explicit command. The automated CI checks do not spend provider credits.

Native clients use the actual Codex and Claude Code CLIs in temporary sessions. Their sole experimental tool is an MCP capability to submit an entire Python forecasting function and inspect its measured validation errors. No general shell or outside retrieval is enabled. The tool runs generated code offline in the same Docker sandbox as the Research OS workers. The methods differ in orchestration, prompt structure and model calls. This does not compare unrestricted IDE sessions.

Codex and Research OS requested gpt-6.3-astra. Claude Code requested Opus and reported Opus 5 and Haiku 4.5 in its usage. All used medium effort. Each arm had 30 minutes, 100,000 reported tokens including cache reads and three candidates. Usage limits are checked after a provider response, so they are eligibility limits, not hard spend limits. The timed interval includes model latency, evaluation, audit execution, final prediction and replay. It excludes data preparation, subsequent independent scoring and the optional post-hoc analysis. Concurrent trials share one host. Tokenizers and cache accounting differ and totals cannot be converted directly to cost.

Six eligible runs consumed 303,379 tokens. Two additional Codex setup runs could not use the interactive tool because tool approval was unavailable. Their 110,981 tokens are excluded from the paired comparison and included in the overall 414,360 total. We corrected the per-tool permission and reran both Codex tasks before scoring. These setup trials were retained separately. The original launch schedule and the restarts mean timing was not synchronized across all arms.

## Run locally

Use the repository root, Python 3.11 or newer, Docker, the [scientific image](../desktop/README.md#scientific-python), signed-in Codex and Claude Code CLIs and the dependencies in requirements-mcp.txt. Choose a fresh output directory. Downloading M4 uses about 100 MB.

```sh
python3 -m pip install -r requirements-mcp.txt
python3 -m bench.challenges .runs/extended/data
python3 -m bench.contest .runs/extended codex claude studio
python3 -m bench.suite .runs/extended
python3 -m bench.compare bench/reference.json .runs/extended/results.json
```

Open report.html in that directory. Add --fail-on-regression to the comparison command to return a failing exit code on lost replay, verification, completion or increased primary error. Interpret deltas in light of model variance. The optional command below executes two extra counterfactuals after the scores are frozen. It makes no further model calls.

```sh
python3 -m bench.ablation .runs/extended
```

The [M4 source](https://github.com/Mcompetitions/M4-methods/tree/master/Dataset) supplies observations. Each task withholds a second original horizon from training and appends the original test. We use 414 hourly series and 256 daily series sampled with seed 241226 from sorted IDs with at least 365 observations. Keep at most 960 training observations. Periods are 24 and 7 respectively. Four consecutive nonoverlapping target windows provide two development evaluations, an audit and the final test. Historical prefixes grow by one complete window. This is a custom experiment, not the official M4 ranking.
