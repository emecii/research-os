# Objectives and worker dispatch

One objective owns an ordered plan, evidence for each step, a separate verification result and an attempt history. The board coordinates the work. It does not run arbitrary code. Workers initiate connections and select their own harness, credentials, permissions and resource limits.

```mermaid
flowchart LR
  A[Professor or MCP lead] --> B[Project queue]
  B --> C[Planner]
  C --> D[Step and prior evidence]
  D --> E[Execution worker]
  E -->|More steps| D
  E -->|All evidence| F[Independent verifier]
  F --> G[Verdict and downloadable report]
  B --> H[Project budget and leases]
```

## What gets checked

**Supported** means the verifier accepted the scope of the reported findings. The CPU worker can reproduce arithmetic. Crossref screening checks only bibliographic metadata. An agent's assessment is a critical review of supplied evidence. None of these labels implies publication readiness. **Disputed** marks a discrepancy and **inconclusive** records missing evidence. All three are completed outcomes. A professor can inspect the original question, context, plan, stage evidence and audit trail before acting.

A lead can enter a different external verifier model. Both model IDs must have compatible workers. Use a separate verifier registration in local mode and a separate project credential in shared mode. Neither an operator nor a machine identity is attested. Use separately controlled machines when institutional policy requires it.

## Capacity and limits

The project starts with four concurrent assignments and 100 dispatches per UTC day. Edit either limit under Worker network. Lowering a limit prevents new reservations above the threshold. Stop an objective to invalidate its active lease. A worker already in a provider call might incur costs before the next heartbeat.

| Scope | Bound |
| --- | --- |
| Objective | 1–6 steps, 3–15 dispatches, 10–300 seconds per dispatch |
| Literature | At least 30 seconds per dispatch, with explicit worker and lead consent |
| Project | 1–32 concurrent assignments, 1–10,000 dispatches per UTC day |
| Claim | 30-second renewable lease with an absolute per-call deadline |

One transaction checks model and stage compatibility, reserves budget, assigns a worker and records the attempt. Only one step per objective is active. Different objectives run concurrently. The daily cap counts objective dispatches including failed or expired ones. It excludes legacy tasks, inline comparisons, provider-internal requests and tokens. Set financial caps with providers.

On the next board operation a lost or revoked lease is released. A compatible worker can retry the unfinished stage if enough calls remain to complete the plan and verify it. The planner may shorten its plan on retry. Exhaustion leaves a blocked objective with prior evidence preserved. A stopped objective cannot be restarted by a late result. An idle queue will wait for a compatible node or the next UTC allowance. There is no deployment-wide queue deadline. Human intervention may be required to recover a failed node.

## HTTP contract

Use the existing project bearer on the shared gateway. All POSTs require JSON. Example body for POST /api/objectives follows.

```json
{
  "objective": "Does the candidate reduce latency, and is the result robust to outliers?",
  "context": "Baseline: 15, 16, 15, 15, 17, 16, 15, 16\nCandidate: 11, 13, 12, 10, 11, 12, 13, 52",
  "model": "cpu",
  "max_steps": 4,
  "timeout": 90,
  "budget": 8,
  "request_key": "example-latency-v1"
}
```

Reuse the same request_key only to recover an uncertain POST. An identical request returns the existing objective. Changed inputs conflict. Optional verifier_model defaults to the execution model. An optional literature_query selects metadata screening and requires nodes with literature access. Browser IDs are generated automatically.

| Endpoint | Behavior |
| --- | --- |
| GET /api/objectives | Project history, newest first |
| POST /api/objectives | Lead creates one study |
| POST /api/objectives/{id}/cancel | Lead stops future work |
| GET /api/workers | Online, busy and offline registrations |
| GET or POST /api/budget | Read capacity or set daily_limit and concurrency as lead |
| POST /api/workers/register | Advertise name, model, harness, stages and optional literature capability |
| POST /api/workers/poll | Present registration ID and secret for one assignment |
| POST /api/workers/heartbeat | Confirm the current lease and refresh presence |
| POST /api/workers/submit or /fail | Submit validated output or abandon the lease |

Agents can also use the MCP tools post_objective, list_objectives and worker_capacity. Give posting privileges only to trusted lead sessions. Treat all submitted and retrieved content as untrusted. Worker processes and secrets stay outside the dashboard.

## Deployment scope

Use [project access](access.md) and [the gateway](deployment.md) for separate machines. Existing project databases acquire objective tables on first use. The development studio is loopback only. The current single-host SQLite coordinator is intended for small internal deployments. The workload network distributes execution, not database replicas. Secret rotation, backup restoration and institutional data approval remain operator responsibilities.
