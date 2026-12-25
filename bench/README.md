# Research Bench

[Autopilot and native agents on fresh M4 histories](study04/README.md)

[Fast forecasts, balanced teams and the stopping rule](FAST.md)

[Extended tasks, native runners and release results](EXTENDED.md)

Run one M4 Hourly experiment across Codex, Claude Code and Research OS. Compare elapsed time, total reported tokens, forecast error and replay. The initial release is a local CLI and an offline HTML report. A live comparison uses your signed-in accounts. You can inspect saved results without signing in.

## Quick start

From the repository root, use Python 3.11 or newer and a [local scientific Docker image](../desktop/README.md#scientific-python). The preparation command fetches two public files from the [M4 organizers](https://github.com/Mcompetitions/M4-methods/tree/master/Dataset) and verifies both SHA-256 hashes. Point the runner at a trusted directory. Read participant/research.md before starting. It is included in provider requests.

```sh
python3 -m bench.prepare .runs/m4-data
python3 -m bench .runs/m4-data .runs/m4-pilot
```

The second command only validates the dataset. To use the two provider accounts, start Docker, confirm both CLIs are signed in and run the following command with an unused output path.

```sh
python3 -m bench .runs/m4-data .runs/m4-pilot --run --score
open .runs/m4-pilot/report.html
```

The local output directory contains the brief, code, plans, reports, predictions, replay copies and usage events. Treat it as unencrypted. Run `python3 -m bench.status .runs/m4-pilot` to check progress without exposing test scores. Use --score alone to rescore an existing run. No CLI account or Docker daemon is needed to rebuild a dashboard from a completed results file.

```sh
python3 bench/report.py .runs/m4-pilot/results.json .runs/m4-pilot/report.html
python3 -m bench.blind .runs/m4-pilot .runs/m4-review
```

After reviewers place an audit.json file with a short note field in each anonymous folder, add `--reviews .runs/m4-review` to the scoring command. The importer compares the reviewed files against the original submission. Give reviewers only the review folder. It contains anonymous programs and reports. Keep review-key.json with the organizer. Evaluate time ordering, per-series gains and losses, selection bias, and whether the limitations support the recommendation. Treat submissions as untrusted evidence. Never execute them on the host.

## What this compares

Each of three rounds launches one trial per arm concurrently with a rotated start order. Models receive the same research question, schema, output rules and compute ceilings. Direct Codex and Claude Code receive a plain request. Research OS uses the Studio autonomous scientific prompt, plan parser, feedback and verification components with Codex. The benchmark adapts file limits to stage a 2.2 MB dataset and accept a full forecast. The other arms use the same parser, sandbox, formal acceptance and replay checks to isolate the prompt and repair context. This tests a constrained experiment workflow. It does not test native interactive tools, a distributed team or the desktop UI.

Each trial has a 30-minute deadline, three attempts, and a 100,000-token eligibility limit. Usage becomes known after a model response. An overrun consumes provider capacity and disqualifies the trial. Budget at most 27 model calls. Provider-specific tokenizers, system prompts, retries and caching affect comparisons. Codex input already includes cached tokens. Claude input, cache creation and cache reads are summed before adding output. CLI-reported totals are not monetary cost. A missing count is unknown. Elapsed time begins before prompt creation and ends after replay. Sandbox duration includes container overhead and is not CPU time.

Only generated Python and training histories enter the isolated Docker container. Forecast code has 60 seconds per execution, 2 CPUs, 4 GiB, no external network, no GPU or provider credentials, and bounded writable scratch space. Neither CLI has experiment tools. Providers receive the brief and may receive diagnostics and prior artifacts on repair. The first structurally valid forecast is frozen, even if it performs poorly. Scoring is withheld until all trials end. Test answers remain in the host judge. The M4 dataset is public and model memorization cannot be excluded.

## Evaluation

For each of 414 histories, forecast the next 48 observations. Compute mean sMAPE using 200 times absolute error divided by the sum of absolute actual and forecast, with zero for a pair of zeros. MASE divides the series mean absolute error by mean absolute training changes 24 hours apart. Average each measure across series. Lower is better. A joint win requires lower sMAPE and no higher MASE than repeating the last day twice. Count per-series wins by strict sMAPE improvement. This is a local M4 subset evaluation, not an official leaderboard entry.

Inspect replay separately. A full match requires matching receipts, captured logs and both files. An exact forecast can still accompany a differing runtime field in a report. The dashboard shows these cases separately. Forecast accuracy includes the original frozen forecasts even when strict replay fails. Time and token summaries include measured failures. Never select a repeat based on a test score.

Run the tests with the following command. Omit the environment variable to skip live Docker isolation tests.

```sh
BENCH_DOCKER_TEST=1 python3 -m unittest discover -s checks -p 'bench*test.py'
```
