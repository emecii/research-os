# Research Bench 04 · Does Autopilot help?

Across two new forecasting panels, the mixed-provider team used the fewest reported tokens and had the lowest average forecast error. It also took the longest. All three workflows finished both problems without a follow-up message. These unattended trials show no advantage in human attention.

| Workflow | Mean time per problem | Total reported tokens | Mean sMAPE ↓ | Mean MASE ↓ | Verified without follow-up |
|---|---:|---:|---:|---:|---:|
| Native Codex | 82.0 s | 133,588 | 10.534% | 1.819 | 2/2 |
| Native Claude Code | 131.7 s | 83,970 | 10.272% | 1.785 | 2/2 |
| Bench Autopilot | 149.8 s | 74,014 | 9.997% | 1.781 | 2/2 |

## Where the advantage came from

| Panel | Seasonal baseline | Codex | Claude Code | Autopilot |
|---|---:|---:|---:|---:|
| Monthly, 36 months | 12.653% | 10.263% | 10.226% | **9.471%** |
| Quarterly, 16 quarters | 12.414% | 10.804% | **10.319%** | 10.523% |

The monthly gain outweighed a quarterly loss to Claude. Compared with Claude, Autopilot used 11.9% fewer reported tokens, took 13.7% longer and reduced mean sMAPE by 0.276 percentage points. Compared with Codex, it used 44.6% fewer reported tokens and took 82.8% longer. Tokenizers and caching differ, so token totals cannot establish dollar savings.

Each problem used 192 fresh M4 histories excluded from both Study 03 cohorts. Lower sMAPE indicates less symmetric percentage error. MASE scales absolute errors by a historical seasonal baseline. The underlying time series are real, and these extended horizons differ from the official competition. This is one run per workflow per problem on a shared Mac. Timing includes replay and excludes the separate judging pass. Each final forecast replayed byte-for-byte and scores agreed with an independent implementation. Replaying code can reproduce its bugs.

## What ran

All arms received the same scientific brief, three submissions, 30 minutes and 100,000 reported tokens per problem. Usage is enforced after calls return. Each sandbox invocation had two CPU cores, 4 GiB and 60 seconds. We ran the four native trials first and started the two team trials while the native trials were in progress. Concurrency and cache effects can change timing.

Native Codex and Claude Code used an experiment tool in fresh restricted CLI sessions. The Bench adapter ran two initial proposals independently, one each from Codex and Claude, and a Codex refinement. It invoked the Studio supervisor's numerical selection rule and cross-checked its choice against the lab scorer. The refinement won both development comparisons. Neither advisor received sealed targets. Codex reported GPT-6.3-astra. Claude reported Opus 5 and a Haiku helper.

Studio's read-only task queue, interruption recovery and three-role review are separate integration checks. The experiment does not measure their causal effect. Standard input closes after launch, making follow-up replies impossible by design. A blocked run would count as incomplete. Measuring attention savings requires longer tasks that actually interrupt people, observing interventions and active time under each condition.

## Reproduce

Read the [protocol](../PROTOCOL-04.md), [per-run records](results.json) and [summary](summary.json). Use Node, Python 3.11+, the scientific Docker image and signed-in CLIs. The run step uses both subscriptions. Use a fresh output folder.

```sh
python3 -m bench.autopilot prepare .runs/bench04
python3 -m bench.autopilot run .runs/bench04
python3 -m bench.autopilot score .runs/bench04
```

To audit an existing complete export, run only the score step against its root. Treat candidate programs as untrusted and keep them inside the sandbox.
