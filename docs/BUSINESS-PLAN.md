# Research OS · Business and product plan

**December 22, 2026 · Internal working plan · Founder review**

## Decision

Start with one small computational research lab. Help a professor turn a question into executable work, match each step to a willing contributor, and decide what the evidence supports. Contributors keep control of their accounts, machines, data and time. The unit of exchange is completed work with evidence.

Build toward three businesses in order of increasing operational responsibility. Start customer discovery for managed research during the lab pilot. Test a paid engagement before investing in a public marketplace. The first 90 days are for validation. All pricing, thresholds and costs below are hypotheses.

| Phase | Who buys and why | Product and revenue | What must be true to expand |
|---|---|---|---|
| 1 · Small labs | A researcher adopts it individually. A professor pays for a coordinated lab. | Free self-hosted core after release clearance, optional hosted individual and team SaaS | Labs save coordination time without worse review quality or loss of contributor control. |
| 2 · Contribution network | Researchers publish bounded tasks. Independent people or labs volunteer, reciprocate or bid. | Invitation-only exchanges first, then a curated C2C marketplace with a fee on accepted paid work | Reliable matching, defensible rights, repeat demand and affordable dispute handling. |
| 3 · Managed research | An organization buys a defined investigation with a deadline and evidence package. | Company-managed infrastructure, authorized contracted contributors, fixed-price scopes and retainers | Comparable investigations earn a positive contribution margin after failures, review and support. |

## The first customer journey

A professor asks whether a latency improvement survives different batch sizes. The planner drafts a baseline reproduction, parallel benchmarks and an independent check. A collaborator sees the exact inputs and budget before offering local execution. Each worker pulls eligible work. If a laptop goes offline, its lease expires and a retry consumes another recorded start. A separate reviewer compares the result with a held-out workload. The professor sees the answer, uncertainty, cost and links to evidence, then accepts, requests changes or records a disagreement.

Git remains the source of code and data references. In our synthetic CEDAR-731 comparison, Git and Research OS returned byte-identical corrections. Research OS blocked self-approval in the tested handoff. Editing a brief still exposed a selected original message. That makes exact disclosure preview a prerequisite for sensitive cross-user pilots. One machine and scripted roles do not establish time savings or adoption.

## Phase 1 · The private lab

**Offer.** Make the lab's available capacity visible. Let a member contribute a bounded amount of work, decline a task or pause future starts. Give the professor a record of every attempt, including dead ends and unfilled requests.

**Adoption.** Recruit one named professor and two collaborators with a real, non-sensitive project. Ask the professor to post the next week's work twice without founder intervention. Invite an outside lab only after internal evidence and permission to share. Test willingness to pay separately from satisfaction.

**Pricing experiments.** Compare free local use with $15 per month for hosted individual automation and $99 per month for a shared lab workspace. Quote institution-specific deployment separately. Measure hosting, onboarding and support per active lab. Keep model and compute charges explicit.

### First 90 active days

Start the clock when people and a project are committed. An owner role must be assigned to a person before each trial.

| Window | Accountable role | Deliverable and decision |
|---|---|---|
| Before day 1 | Founder and PI | Confirm project ownership, employer and institutional release permissions, consent, data rights and the lab's budget. No external publication before clearance. |
| Days 1–14 | Founder | Observe three real handoffs using Git, README and review. Record questions, failures and idle resources. Stop platform expansion if there is no recurring coordination problem. |
| Days 15–35 | Platform engineer | Connect CPU workers on Mac and Linux. Demonstrate explicit disclosure preview, pause, reconnect, per-credential caps, project limits and independent verification. Run an offline recovery drill. |
| Days 36–55 | Research engineer | Split a question into dependent jobs, compare predictions to observed durations, and test clean cases plus planted errors. Track false accepts and false rejects. |
| Days 56–80 | Lab lead | Freeze features except safety fixes. Run 16 matched assignments across Research OS and protected Git pull requests with CI. Alternate order and people, record all assigned tasks and voluntary reuse. |
| Days 81–90 | Founder | Have a second lab complete a real workflow unaided. Review adoption, safety and willingness to pay. Choose release, integration-only or stop. |

**Proposed decision rule.** Compare median active coordination minutes per assigned task for sender and recipient together. Also report the raw completion counts, time to a checked result, questions, abandonments and reasons. Require at least 25% less coordination time, no lower completion rate, no additional false acceptances, no unintended disclosures and two unprompted repeat contributors to expand. Report the small sample as directional. Pause for any disclosure or unauthorized execution. If only artifact transfer helps, narrow to a Git integration. If neither coordination nor repeat use improves after one retest, stop the standalone product.

## Engineering sequence

1. **Contribution controls and metering.** Start with existing CPU-first objective workers. Record starts by UTC day, submitted attempts, failures, stops and elapsed time by harness. Enforce a personal pause and daily start cap in addition to project limits. Distinguish registered capacity from measured utilization.
2. **Consent and task matching.** Show allowed material, dependencies, hardware, model, timeout, verification criteria and destination before accepting work. Support manual acceptance first, then trusted allowlists and local schedules. Pause on demand. Keep private session execution separate.
3. **Evidence and verification.** Pin input hashes, environment, seed, script, output, contributor and review. Distinguish reported, replayed, independently reimplemented and challenged findings. Keep acceptance as a separate human decision. Conflicts stay visible.
4. **Measured optimization.** Record provider-reported usage when available, CPU and GPU telemetry with permission, queue time, retries and reviewer minutes. Compare routing policies on equivalent outcomes. Unknown cost remains unknown. Add GPU and cluster adapters only after CPU recovery and budget controls work.
5. **Private federation.** Allow explicit invitations, scoped exports and revocation across labs. Require isolation, incident response, attribution, reproducible checks and data retention agreements before expanding reach.

**System boundaries.** The coordinator publishes work and accepts evidence. A contributor's machine authenticates locally and pulls eligible jobs. No pooling of credentials, selling account access or assumption that personal plans allow unattended third-party jobs. Confirm provider and institutional permissions per workflow. Use approved APIs, organizational resources and contracted infrastructure for client delivery. Treat external tasks and attachments as untrusted. Minimize disclosure, isolate execution, deny network by default for experiments and require approval for external effects.

## Phase 2 · A marketplace for completed tasks

Begin with one repeatable category such as reproducing a public benchmark. Recruit requesters before building open discovery. Publish only sanitized, licensed inputs. Anyone eligible can claim a public task, subject to the task owner's access, expertise and conflict rules. Private work stays invitation-only.

- **Task contract.** Define artifact versions, acceptance tolerance, resource ceiling, deadline, cancellation, attribution, IP rights, negative results and independent reviewer before claiming.
- **Lifecycle.** Publish, match, claim with expiry, execute, submit evidence, verify independently, accept or dispute, settle, preserve a receipt. Pay for a valid negative result when the protocol was followed.
- **Participation.** Start with voluntary work. Trial nontransferable reciprocal credits in a trusted lab. Add paid bounties only after payment, dispute, fraud, privacy and legal processes exist.
- **Economics.** An illustrative $1,000 budget pays $800 to the contributor and $80 to an independent verifier, leaving $120 in platform fees before processing, refunds, support and losses. Measure net contribution per accepted task and per posted task.
- **Gate.** Run 20 invitations before opening supply. Seek at least 15 on-time verified returns, three repeat requesters and positive net contribution on paid tasks. Track no-bids and unresolved disputes. If matching stays manual, keep a curated service.

## Phase 3 · Research as a service

Start with reproducible computational questions such as inference optimization and benchmark replication. Sell a scoped investigation with evidence, including honest negative findings. Avoid guaranteeing discoveries. The company owns delivery, staffing, capacity planning, security and remediation.

**First paid pilot.** Ask a client to specify one workload, a baseline, quality guardrails and an allowed spend. Quote a fixed scope with stop conditions. Deliver a reproducible environment, benchmark results, uncertainty, failed approaches, cost breakdown and recommendation. Secure permission before using client artifacts outside the engagement. Do not use private research for cross-client learning by default.

### Test the cost thesis

Higher utilization spreads fixed capacity costs. Lower incremental cost requires fewer expensive calls, less rework, more reusable environments or lower incremental compute prices. Measure both. Never count donated labor or personal subscriptions as free commercial supply.

| Illustrative $10,000 engagement | Early delivery | Target at scale |
|---|---:|---:|
| Model inference | $2,000 | $800 |
| CPU and GPU execution | $1,500 | $700 |
| Research labor | $3,000 | $1,500 |
| Independent verification | $1,000 | $800 |
| Delivery operations | $500 | $300 |
| Total delivery cost | $8,000 | $4,100 |
| Gross profit | $2,000 | $5,900 |
| Gross margin | 20% | 59% |

These are scenarios, not a forecast. Include retries, idle commitments, licensing and all reviewer time. Track marginal cost of the next comparable job separately from total cost divided by volume. Test cheaper routing, batching, cached public environments and early termination against a fixed quality benchmark. Before buying capacity, require three paid comparable pilots, a repeat order and positive contribution after direct costs. If review effort rises with every job, narrow the scope or reprice before scaling.

## Decisions for the next lab meeting

- Name the professor, collaborators, project and independent reviewer.
- Pick a baseline task with a known answer and one open question.
- Agree on allowed data, provider permissions and a daily contribution budget.
- Schedule the first observed handoff and record the first point where someone needs help.

The immediate investment is in the lab workflow. Public listings, payments, commercial infrastructure purchases and automated pricing remain future decisions.
