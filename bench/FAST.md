# Research Bench 03 • When to stop early

[Live study](https://107.170.16.15/efficiency.html) · [Protocol](PROTOCOL-03.md) · [Trial records](study03/results.json) · [Transfer scores](study03/transfer.json)

The local forecasting route took a median 3.8 seconds compared with 155.7 seconds for the full research team. All three local trials skipped the model call. Their average sMAPE increased 2.27% relative to the team, exceeding our 2% tolerance. Use this route to get a quick first result. Keep the full team available for accuracy-sensitive work.

| Workflow | Median elapsed | Total reported tokens | Mean test sMAPE | Mean MASE | Transfer sMAPE |
|---|---:|---:|---:|---:|---:|
| Fast path | 3.8 s | 0 | 8.623% | 1.271 | 9.535% |
| Full Research OS | 155.7 s | 128,368 | 8.431% | 1.254 | 9.212% |
| Native Codex | 65.7 s | 191,306 | 8.572% | 1.209 | 9.188% |
| Native Claude Code | 112.1 s | 126,160 | 9.197% | 1.400 | 9.706% |

The full team had the lowest primary error on weekly and monthly data. Codex won quarterly, had the lowest average scaled error and narrowly led on transfer. Each frequency has equal weight. All 12 submissions beat their seasonal baseline on both metrics, replayed exactly, and passed a second decimal calculation. We ran one trial per workflow per frequency, so speed and quality differences are descriptive. All three problems are from the public [M4 dataset](https://github.com/Mcompetitions/M4-methods/tree/master/Dataset).

## Choose the workflow

- **Fast** starts two local Python methods. One estimates seasonality and damped trend at two scales. The other combines forecasts using past errors. The selected method must improve on seasonal repetition by at least 5% on each development window without increasing MASE or triggering a warning. Otherwise the runner requests a Codex refinement. A passing check does not guarantee performance on future observations.
- **Balanced** starts two independent Codex proposals and uses the same stopping rule. A [retrospective replay](study03/balanced-replay.json) picked the initial winner on all three panels. It would have consumed 79,355 tokens, saving 49,013 (38.2%) versus the full team. Its mean sMAPE was 8.499%, up 0.80% relative. We executed those initial methods on the test set separately. No separate live latency or transfer claim is made for this mode.
- **Full** always requests refinement, then locks the lowest development error among eligible candidates. It remains the reference workflow.

Token counts cover participant inference. They exclude engineering, judging and building reusable methods. The fast route embeds domain knowledge. These results cannot establish equivalent gains for unfamiliar scientific tasks. Provider tokenizers, cache accounting and concurrent loads differ. The workflows ran on the same Mac, at different times with overlapping jobs. Every sandbox was capped separately at two CPU cores and 4 GiB. Calls use a 30-minute trial deadline and an eligibility limit of 100,000 tokens checked after each response. Actual costs may exceed this limit if a call overruns.

## Reproduce

Follow the [environment instructions](EXTENDED.md#run-locally). Use a new batch directory. The preparation command downloads checksum-pinned M4 files. The fast command can make a provider call if the checks fail. Balanced always uses your Codex account.

```sh
python3 -m bench.efficiency prepare .runs/quick
python3 -m bench.efficiency fast .runs/quick
python3 -m bench.efficiency balanced .runs/quick
```

The two modes write fast.json and balanced.json. To run all four live workflows and inspect the comparison use a separate fresh directory. The supplement executes additional sandbox checks, with no further model calls.

```sh
python3 -m bench.efficiency prepare .runs/study03
python3 -m bench.efficiency run .runs/study03
python3 -m bench.efficiency score .runs/study03
python3 -m bench.efficiency supplement .runs/study03
python3 -m bench.reuse .runs/study03
python3 -m bench.efficiency_report .runs/study03
```

Open report.html in the batch directory. Programs supplied by agents must stay in the sandbox. Each test uses the same 192 series per frequency across workflows. Transfer uses another 64 IDs per frequency with no method updates. The forecast horizons are 26 weeks, 36 months and 16 quarters. The 52-week reference is an explicit seasonal baseline for this study. This is a custom evaluation, not an official competition ranking.
