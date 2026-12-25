# Research OS design and pilot guide

## Protect researcher attention

Every interaction spends a researcher’s attention. Reserve it for decisions where their judgment changes the outcome. If the software already has the information, use it. Prepare reversible work locally, show what happened, and make corrections easy. Ask before sharing private material, granting authority, spending resources or making irreversible changes.

For example, a researcher returning to a long conversation should choose the session once and immediately see where they left off. Use a readable saved summary when available. Label excerpts honestly when a summary is missing. Offer editing and manual selection as optional controls. Preserve the original, existing edits and unsent work. Only an explicit send can take context outside the notebook.

During product review, name each required decision and explain its value. Test the common path, a mistaken default and recovery. Track time to useful work, required decisions, abandoned starts, correction effort and unintended disclosures. A faster flow that silently shares more data fails review.

## Consent at the boundary, autonomy within the boundary

**Send** is the instruction to deliver a typed message to the selected conversation. Keep the provider and pending additions visible at the composer. For an established read-only conversation, remember the notebook, provider, thread and workspace in the encrypted native vault. Offer **Ask next time** in notebook permissions. A different notebook, thread, provider or workspace cannot borrow that permission. No chat permission grants shell access.

Ask at the point of a meaningful change. Examples include moving context to another provider, disclosing new private material, approving an experiment or new budget, publishing externally, or applying an irreversible edit. An approved plan can retry and continue within the same scope and original deadline. Never treat an old plan as authorization for the next one. Opening a draft, checking local files or reviewing a prior result consumes no provider budget.

Use action labels that describe the next transition. A completed plan offers a follow-up draft. A paused queue resumes remaining work. A decision opens the relevant review. File checks alone must never look like an active research run.

## Preserve research continuity

Researchers should be able to change agents without reconstructing previous work. A provider owns its conversation. Studio tracks the project, per-provider conversation IDs, checkpoints, evidence references and local drafts. A preview helps identify a conversation. Native continuation uses its saved ID and working directory. If another app owns the thread, ask before creating a branch. Preserve the original boundary of a fork when retrieving historical evidence.

For a new provider, prepare a question-specific handoff locally. Separate observations, decisions and unresolved hypotheses, retain source references, and let the researcher inspect the outgoing text. Preserve a private local channel for notes. Check a handoff against an early constraint, a recent result and an unresolved limitation, then restart and ask a follow-up. Missing context must be visible. Never claim verification from an excerpt or hash alone.

## Current system

```mermaid
flowchart LR
  P[Professor board] -->|Post and review| A[Project-scoped JSON API]
  M[Agent client] -->|stdio| B[MCP bridge]
  B --> A
  F[research.md] --> W[Local worker CLI]
  W -->|Claim, update, submit| A
  W --> D[CPU campaigns and checkpoints]
  P --> C[Inline comparison] --> A
  W -. explicit opt-in .-> H[Codex, Claude or trusted executable]
  A --> S[(SQLite)]
  A --> U[Evidence store]
  U -. explicit archive .-> E[Private GitHub repo]
```

The API owns the task state. A worker reads a queue snapshot, selects the oldest matching open tasks and runs them sequentially within its limit. A claim is atomic. The server stores the digest of a random lease. Progress renews the 30-minute lease. Only the holder can submit, report or release. An expired claim returns to the queue on the next read or eligible operation. Recovery prevents a stale submission but cannot stop an old process from consuming compute.

| Action | State change | JSON fields |
|---|---|---|
| POST /api/tasks | New → open | title, description, criteria array, model |
| claim | Open → running | worker, model |
| progress | Running → running | lease, message |
| release | Running → open | lease, message |
| submit | Running → review | lease, findings, artifacts URL array |
| reopen | Review → open | message |
| accept | Review → accepted | message |

GET /api/tasks lists newest first. Send action requests to POST /api/tasks/{id}/{action} with application/json. Claim returns a lease alongside the task. The MCP bridge keeps that secret in memory per stdio session. Reopening preserves earlier submissions. Model matching uses a declared string. No hardware enforcement or model attestation exists.

## Shared pilot

Use the [gateway](deployment.md) for a single shared host. Each credential belongs to one project. Lead decisions, cancellation and comments are attributed. The server verifies claim ownership and revocation inside the same transaction as each update. Attachments share the project boundary. The CPU comparison endpoint accepts two small samples and runs a fixed seven-step recipe. It rechecks authorization before recording the result. For asynchronous campaigns, the local worker executes the recipe and reports progress between steps.

## Scaling beyond the pilot

Separate the project, task definition, attempt, evidence revision and review decision before enabling concurrent replication. Retain the API state transitions. Move coordination to a transactional shared store with per-project access checks, idempotent writes and scoped short-lived worker credentials. Workers initiate outbound connections. Each permitted attempt receives an expiring resource reservation, a read scope for inputs and a write scope for its own outputs. Only reviewed package versions can execute unattended.

A shared harness catalog should let a researcher inspect a recipe, compare required privileges, run a synthetic test and pin the approved version. Keep package installation separate from task execution. A harness version is durable even when its worker disappears. No persistent agent persona is required.

## First professor session

1. Use a clean database and the synthetic demo. Ask the professor to describe what they expect to happen after posting. Observe without coaching.
2. Run the worker. Ask which evidence supports the conclusion and whether they can locate the original criteria.
3. Ask for a second pass excluding the maximum. Observe whether they can compare the two submissions and explain the decision.
4. Ask them to draft a real, non-sensitive question. Record gaps between the brief and what a worker would need. Do not send it to a provider during this session.
5. Capture time to post, questions asked, missing evidence and confidence in the decision. Use the [pilot scorecard](PRD.md) before prioritizing the shared rollout.

## Parallel delivery

| Work | Deliverable | Integration boundary |
|---|---|---|
| [Board](https://github.com/emecii/research-os/issues/1) | Posting, live status, review | JSON task projection |
| [Server](https://github.com/emecii/research-os/issues/2) | State transitions and recovery | Atomic claim and history |
| [Worker](https://github.com/emecii/research-os/issues/3) | Markdown and harness adapters | Submission contract |
| [Integration](https://github.com/emecii/research-os/issues/4) | MCP, docs and tests | CLI and stdio round trips |

Next, observe professor sessions and test recovery with an institutional deployment. See [the backlog](https://github.com/emecii/research-os/issues).
