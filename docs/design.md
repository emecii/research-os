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

## Continuous Autopilot on this Mac

In a completed notebook, choose **Plan next tasks** and enable **Continue toward objective**. For a new delegation, choose one local provider and turn on **Autopilot** first. Edit the objective if needed. Select **Start Autopilot** and review the combined time and task allowance once. The shared context preview shows the saved evidence to be sent. The research timeline and activity logs stay local.

For Codex and Claude Code, **Until objective or deadline** shares one wall clock budget across the selected tasks, analysis, retries and reviews. Choose 1–60 minutes (default 11). Each follow-up lasts at most two minutes and each supervisor review at most 10 minutes or the remaining plan time, whichever is shorter. There is no fixed number of follow-ups. The deadline is a ceiling. Stop early when the reviewer accepts the result, further work would repeat prior analysis, a necessary decision arises or a review fails. Provider usage applies without a token or price cap.

For longer projects, fill in **Paper goal (optional)** and use **Research objective** for the opening question. The reviewer may challenge the current result or choose a distinct next question that advances the paper. The paper goal carries forward to the next draft, with fresh approval for a new budget. The goal does not extend permissions. The reviewer should name the missing evidence or human decision when no productive work remains. Check **Research timeline** for the question, evidence and rationale. Ending the run does not certify a paper for publication.

**Live activity** shows timestamped runner events and the time since the last update. Silence does not establish a hang. Task activity retains the last 120 transitions per plan. Direct chat activity disappears after the response. The console omits commands, prompts, private reasoning and raw provider output. Open **Research timeline** for saved findings, input dependencies, decisions and the run log. Older plans only have the records they originally saved.

Autopilot can ignore routine continuation questions after a usable answer, check simple percentages locally and advance independent branches. An optional council reviews claims using separate turns with the same provider. An agent may signal completion or lack of progress. Normalized duplicate answers also end the reserve. These checks cannot guarantee scientific novelty or correctness. A reported conclusion still needs evidence.

**Keep current limits** excludes a request for new authority. **Draft an alternative** prepares a new plan without approving it. Unrelated tasks may continue. Resolve a disputed interpretation only when its limitations are acceptable for the downstream task. Pausing ends the current grant. If the app closes unexpectedly, reopen it before the original deadline for eligible recovery. Sleep consumes wall time.

## Independent completion review

The reviewer defaults to the worker’s provider in a fresh conversation. To have Claude Code challenge Codex, choose **Claude Code** under **Completion reviewer**. Both providers receive the objective, shared context and relevant answers. For long runs the worker receives the initial results and the three most recent follow-ups. The reviewer also sees up to eight prior checks. Full answers remain in the notebook. Each new task comes from a fixed Studio template after a grounded review. A suggested check cannot authorize experiments, access new files, switch providers or publish to a lab.

The supervisor evaluates whether the objective has actually been met. A continuation must quote the current answer and identify a distinct check that the next approved task can perform. The runner treats the check as guidance within the original brief. A grounded negative result can be complete. Repetition, missing evidence, an interrupted review or insufficient remaining time can end a run. A need for new authority holds dependent work. No verdict can extend the original task or time allowance.

**Research timeline** displays the reviewer, reason, quoted evidence and suggested check. The native grant reserves each review before calling the provider and saves the reply for recovery. Completion is a judgment about the requested work. Scientific verification requires independent evidence.

Fixed budgets remain available for one, two or three follow-ups. In those plans the same provider reviews intermediate follow-ups only while another slot remains. The final slot has no independent completion review.

## Conference discovery in Studio

Open **Conferences** in the sidebar. Search upcoming calls by topic or name. Check the first required deadline before planning around a full-paper deadline. The four featured calls link to official sources. Community listings are leads to verify. Refresh retrieves only the public CCFDDL feed. Searches and notebook contents stay on the Mac.

Search previous proceedings by title and select examples to keep in a local study note. The bundled 2026 index covers ICML, ACL long papers, IJCAI proceedings and COLT. Proceedings counts can include other tracks and can differ from acceptance totals. Curated questions are editorial suggestions. Accepted examples alone cannot reveal the reasons for acceptance. Compare the closest paper's claim, evidence and weakest assumption with your own before revising.

Regenerate public metadata with `python3 scripts/venue_index.py`. Review featured cutoffs, source links, examples and coverage separately in `desktop/offline/venues.js` and the native URL allowlist. Run `checks/venues_ui.py` against the built bundle before shipping.

Select **Related to this notebook** for local recommendations. The ranking uses the notebook title and up to six recent saved user questions or notes, truncated at 2,400 characters each. It excludes the unsent draft, assistant replies and generated conference lists. Shared title words and curated topic tags are labeled separately. Lexical matches work best in English and are starting points for reading, with no implication of novelty or acceptance.
