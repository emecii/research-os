# Research OS · 90-day product roadmap

**December 22, 2026 – March 21, 2027** · Internal pilot · Working name

Research OS helps a lab carry a research question across people, agents and machines while preserving the evidence behind each conclusion. Start with one professor and a small computational research group. Open the source only after an independent lab can repeat the workflow.

## The workflow that decides whether to continue

A professor develops a result for four cases with Codex on a Mac. They share a question, assumptions and selected evidence with a student. The student continues with Claude on Linux, tests the generalization and submits a result. A second collaborator reproduces it in a clean environment. The professor sees the conclusion, limitations and evidence, asks for a correction or accepts the contribution, and exports a paper-ready record.

**Primary measure** — the share of delegated tasks that another person completes and the professor accepts without a meeting to reconstruct context. Count all tasks assigned during the pilot, including abandoned ones. Record why each stalled. Track time to first useful result, review time and successful independent reproductions alongside the acceptance rate.

## Baseline before this cycle

The private M8 pilot supports scoped accounts, CPU workers, a harness catalog, a research graph, private sessions, selective handoffs, macOS login agents, isolated Python experiments and budgeted autonomous loops. Codex and Claude have each completed a two-run test. Those checks used one Mac. Independent cross-machine lab adoption remains unproven.

Current friction includes per-session runner setup, lengthy reports, and manual work to share and reproduce evidence. The browser is the collaboration surface. Local provider credentials stay on the contributor's machine. The first desktop client will use the cloud board and launch locally installed agents. Offline editing and synchronization require separate work.

## Delivery plan

Dates and targets below are proposed decision points. M9 and M10 run in parallel. Later milestones depend on pilot evidence.

| Period | Milestone and lead | Deliverable | Exit test |
| --- | --- | --- | --- |
| Days 1–14 · Dec 22–Jan 4 | M9 · Research UX | Answer-first reports, limitations, run links, original response, Markdown export | A professor locates the answer and opens supporting evidence in under 60 seconds. Export preserves qualifications. |
| Days 1–30 · Dec 22–Jan 20 | M10 · Desktop | Mac app discovers Codex and Claude, launches an approved session, and explains missing dependencies | After initial setup, create two sessions without Terminal or a manually copied runner key. Closing the app stops its workers. |
| Days 15–30 · Jan 5–20 | M11 · Collaboration | Handoff preview, explicit recipient, open questions, selected inputs and pinned run references | Codex on Mac to Claude on Linux. The student continues without a meeting and an excluded note stays private. |
| Days 31–45 · Jan 21–Feb 4 | M12 · Distributed work | Contributor availability, task requirements, resource commitments, expiring claims and recovery | Two machines accept separate work, recover from one disconnect and return attributable results without sharing provider secrets. |
| Days 46–60 · Feb 5–19 | M13 · Verification | Independent replay, mismatches, review states and correction history | A second contributor reproduces a result and catches an intentionally altered output. The UI distinguishes reported, reproduced and accepted. |
| Days 61–75 · Feb 20–Mar 6 | M14 · Lab memory | Claim-to-evidence links, credit, failed approaches and portable project export | A new student explains one rejected approach, finds the evidence and continues the project from an export. |
| Days 76–90 · Mar 7–21 | Release engineering | Clean self-host install, example project, security and license review, external trial | An independent group installs, runs and verifies the example without live help. Make a documented release or defer decision. |

## Decision gates

- **Day 30 — daily use.** At least two internal users start research on three separate days in one week. Observe an installation from a clean Mac. If setup dominates, fix it before expanding infrastructure.
- **Day 60 — lab value.** Pilot with one professor and three to five researchers. Aim for at least four of five delegated tasks to complete without a context meeting, two independent replays and a median initial review under five minutes. Report raw counts and exceptions given the small sample.
- **Day 90 — external readiness.** Ask two outside labs to try the public-data example privately. Target first verified result within 30 minutes on a supported machine. Publish only after at least one independent success and all release safeguards pass. If handoffs still need extensive assistance, continue the private pilot.

Use voluntary observation and a short debrief. Collect timings, task outcomes and reasons for failure with consent. Exclude raw research content, credentials and private prompts from analytics.

## Open-source release checklist

- [ ] Select a license after auditing ownership, dependencies, bundled clients and example data. Document attribution and third-party provider requirements.
- [ ] Review the full proposed release history for secrets, pilot identifiers, personal data and unpublished research. Keep the pilot database, backups and credentials private. Rotate any exposed keys.
- [ ] Replace deployment-specific defaults with documented configuration. Test clean install, upgrades, backup, restore, export and deletion.
- [ ] Document trust boundaries, local permissions, network use, credential storage, resource ceilings, stop behavior and a vulnerability reporting channel.
- [ ] Publish a versioned handoff schema, a synthetic example, contributor guide and repeatable acceptance tests. Sign and notarize public macOS builds.
- [ ] Validate the public name before buying a domain. Keep the existing pilot private and separate from public demo data.

## Scope and economics

Keep the desktop client, local execution, self-hosted collaboration, handoff format and reproducibility tools useful without a paid service. Test demand for managed hosting, institutional administration and managed compute only after repeat usage. Contributors retain control of their accounts and resources.

Hold M15 (GPU and cluster scheduling) and M16 (paper writing and Overleaf integration) until pilot teams identify them as bottlenecks. Defer a public compute marketplace, model training and a general-purpose editor. Continue using the existing pilot server and contributor-owned compute unless a measured need justifies new spend.

## First pilot session

1. Start a blank session, choose an installed agent and ask one bounded question.
2. Approve two CPU experiments, three model calls and five minutes. Use synthetic inputs and save a CSV.
3. Read the conclusion and limitations, then open the underlying run. Compare the CSV with the reported numbers.
4. Delegate a follow-up to a different person using a different harness. Include one private note as an exclusion check.
5. Reproduce in a clean environment, review the contribution and record where either person needed help.

**Review log template** — date · lab · workflow · time to first result · handoff outcome · review minutes · replay outcome · blocker · next decision · owner
