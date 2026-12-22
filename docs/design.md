# Research OS design and pilot guide

## Current system

```mermaid
flowchart LR
  P[Professor board] -->|Post and review| A[Loopback JSON API]
  M[Agent client] -->|stdio| B[MCP bridge]
  B --> A
  F[research.md] --> W[Local worker CLI]
  W -->|Claim, update, submit| A
  W --> D[CPU statistics]
  W -. explicit opt-in .-> H[Codex, Claude or trusted executable]
  A --> S[(SQLite)]
  P -. follow evidence links .-> E[GitHub or Drive]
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

## From local to shared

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

Next, run professor observation, project access controls and artifact versioning in parallel. Shared access depends on the last two passing their isolation tests. See [the backlog](https://github.com/emecii/research-os/issues).
