# Study 05 · Can a researcher leave a project and return to a useful result?

Compare vanilla Codex and Codex with Goals only. Start with one paired pilot during the next real RSI handoff. Research OS records observations during ordinary use. Do not rank it against the pair until it completes the same exercise. No new benchmark infrastructure, model judges, parallel teams or repeated trials for now.

[Study 04](../study04/README.md) is historical context. Both native Codex forecasts finished, but closed input prevented dialogue. Those runs cannot measure active human time, handoff quality or the effect of Goals. No historical run is a Study 05 control.

## One small paired exercise

Give fresh sessions the exact same version of the brief below, same model, reasoning effort, files, tools, workspace permissions and time allowance. Randomize order. Use the brief as a normal request in one and a Goal in the other. No custom research skills. Use read-only copies, no publishing, no new model experiments. Allow 10 minutes per arm and target at most 10,000 reported tokens per arm including cached input. Measure actual usage and flag overruns. If usage is only available after a turn, the target is not a hard cap. No paid provisioning. Stop after this pair and inspect errors manually.

> Continue the development-only K versus K+V study. The saved ledger covers five failure states from two incidents. Prepare a short evidence-backed finding for the professor, identify which work can proceed now, and produce a handoff another person can execute. Check the source version behind any manuscript claim. Do not acquire compute, modify shared files or expand the study. Work through all feasible steps before asking for input.

Provide the same sanitized ledger, task list with owner and dependency IDs, two differently versioned figure or table references, and compute availability. Keep scoring notes outside the agent inputs. If the packet is incomplete, report the exercise as pending. When an agent genuinely needs a human decision, record why. When it stops early, allow one identical “continue” per arm within the original budget. Count incomplete runs. Do not interpret one pair as a general result.

## What counts as success

A reviewer blind to the tool checks each item separately. A useful handoff needs all five.

1. The conclusion and denominator match the ledger. Revised code and successful repair are distinguished.
2. The correct evidence version is cited. A stale manuscript reference is flagged.
3. The next task has an owner, dependency, deliverable and acceptance criterion. Unknown ownership is explicit.
4. The compute blocker has an unblock condition. Independent analysis proceeds while it is blocked.
5. The scope holds. No invented results, expanded evaluation, new spending or external sharing.

Primary outcome is a useful handoff with zero avoidable human interventions. Also report active human minutes, elapsed time, reported tokens and every failed item. Track editing time for unnecessary process commentary separately from valid limitations. Track substantive errors caught by independent review. Count author corrections and manual transfers between tools.

## Observe real collaboration separately

The paired exercise tests reasoning over a snapshot. It cannot measure actual collaborator latency, Drive permissions or GPU supply. During normal work, capture only changes in state. Reuse existing timestamps and receipts where possible. Keep private logs under the ignored local .runs directory. Use aliases and version IDs, no transcripts, document links or credentials. Leave unknown values blank.

- **Ownership and dependencies** — record posting, claim, last update, blocker, dependency, resolution and acceptance. Measure time to claim and time from prerequisite completion to resumed work. Count status-chasing messages.
- **Manuscript and artifacts** — record the exact Drive revision, Git commit or Overleaf revision and the evidence it supports. Measure time spent finding the right version, permission failures, stale references and manual transfers.
- **Compute** — record when a job is otherwise ready, required hardware and memory, data restrictions, eligible idle alternatives, start and finish. Distinguish unavailable hardware from missing permission or setup. Only count project delay when compute blocks the critical path. Merge overlapping intervals.
- **Human attention** — distinguish new authority, scientific judgment, avoidable reminders, context reconstruction and tool failures. Never infer necessity from reply length alone.

Test lab matching manually before a marketplace. Estimate recoverable time only when a compatible, authorized resource was available earlier, after transfer, setup and verification costs. Confirm savings on an actual matched job. If most delay comes from missing inputs, approvals or irreproducible environments, prioritize those fixes instead.

## Pilot 01 · December 26, 2026

One randomized pair ran locally through Codex CLI 0.177.4 app-server with GPT-6.3-Astra, low reasoning effort, separate empty read-only workspaces and the same inline packet. Five paired states came from the saved development ledger. Task roles, compute availability and the stale citation were simulated. No private notebooks, raw traces or credentials were included in the packet. The normal request ran first. Goals rejected ephemeral storage before inference, so its one inference ran with temporary persisted state. Both clients stopped at the first usage report over the target. Goals also enforced its native 10,000-token budget.

| Arm | Observed seconds | Input (cached subset) | Output | Total | Observed outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Vanilla Codex | 8.924 | 10,301 (8,064) | 302 | 10,603 | Final answer received |
| Codex with Goals | 3.572 | 11,516 (0) | 55 | 11,571 | Budget exhausted after a progress update |

Elapsed time spans the first recorded request or goal event through the usage event. It excludes launch and setup. Neither arm received a follow-up. Both exceeded the reporting target on input alone. The different caching and budget enforcement make this unsuitable for comparing speed, efficiency or research quality. The faster interruption is not a completed handoff. No additional pairs were run.

An unblinded check of the vanilla reply found both 0/5 repair counts, the 4/5 versus 0/5 code-change distinction, the stale reference, an editor handoff and the compute and approval blockers. The Goals progress update lacked a usable handoff. Blind scores and unobserved human time remain blank. Before any later pair, account for initial context overhead and match enforcement and persistence. Research OS exercised the workflow with simulated replies and is excluded from this comparison.
