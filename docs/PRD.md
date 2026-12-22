# Research OS

Product review draft · December 22, 2026 · Internal lab pilot

**The first test is whether a professor can hand off a question once and return to a decision.** A researcher supplies a local worker. The worker picks compatible CPU tasks, reports progress and returns evidence. The professor can accept the report or ask for another pass without coordinating the run in chat.

## What the professor sees

A single board puts work awaiting review within reach. Each brief includes a question, instructions, a model requirement and observable success criteria. Each review shows the result, evidence links, execution history and the original brief together. An inconclusive or negative result qualifies if it answers the brief. Acceptance records a review decision and makes no claim of scientific validity.

**Example.** A professor asks whether one extreme observation changes the average enough to affect a conclusion. A local worker calculates summary statistics. The professor requests a sensitivity analysis, then reviews the second submission against the same criteria. A change of question deserves a linked new task. The first prototype supports the review loop. Linked tasks and immutable run comparisons follow in the shared pilot.

## Who controls what

- **Professor** sets direction, constraints and the threshold for review. Routine execution should require no intervention.
- **Contributor** chooses the machine, harness, model and execution limits. Provider credentials stay local. The lab eventually accepts six forms of contribution including subscription capacity where permitted, API budgets, compute, reusable harnesses, human expertise and datasets or environments.
- **Worker** can disappear between tasks. A temporary claim protects each execution. The durable record belongs to the project. Persistent agent identity and enterprise hosting remain open decisions.
- **Lab administrator** will control membership, data classification, approved providers and harness versions before shared deployment.

## Milestones and release gates

### M0 · Local CPU prototype

Run on one trusted computer. Post a task in the browser or from research.md, discover it from an agent, claim it once, record progress, submit findings and review. Include a deterministic CPU example and explicit opt-in adapters for common harnesses. Verify contention, expired claims, invalid submissions and a full round trip without provider credentials. Store evidence links only. Use synthetic data.

### M1 · First professor and shared lab pilot

Start with one observed local session. Then add authenticated lab membership, project boundaries, scoped worker tokens, a stop control, immutable attempts, comments and an audit trail. Integrate one artifact destination chosen from GitHub and Google Drive. Capture revision, author, digest and access policy. Verify cross-project denial, revocation during a run, failed upload recovery and preservation of prior submissions. Require these checks before connecting separate machines.

### M2 · Bounded autonomous research

Let the professor set a question, permitted data sources, review triggers and a campaign budget. A planner proposes a dependency graph. Admit child tasks automatically only inside policy. Reserve budget before dispatch and cap time, cost, concurrency, retries and depth. Pause on conflicting evidence, missing permissions or exhausted funds. Deduplicate equivalent proposals. Test a multi-step campaign, a failed worker and a runaway proposal loop. No extra dispatch may occur after a stop.

### M3 · Internal harness exchange

Let contributors publish a versioned package with a manifest, entry point, supported models, CPU and memory needs, network and file permissions, example task, evaluation results and license. Show a permission comparison on upgrade. Require isolated test runs, lab approval, immutable digests, opt-in installation, rollback and revocation. Prove a second contributor can reproduce the example and a revoked version cannot start. Never execute installation commands from a task body.

### M4 · GPU and advanced deployments

Add explicit accelerator requirements, VRAM and driver matching, reservations, quotas, checkpoints and preemption. Verify resumption and accounting on a lab cluster before admitting GPU tasks. Evaluate hosted long-running agents separately using evidence from the pilot. GPU support does not depend on resolving agent identity.

## Pilot scorecard

Proposed targets for the first ten suitable CPU tasks with one professor and two contributors. These are hypotheses to test.

- At least eight reach review without manual intervention between posting and submission. Count failed and abandoned tasks in the denominator.
- Median professor time to post a brief stays below three minutes. Median daily triage stays below fifteen minutes. Measure active time by observation with consent.
- Every accepted submission has inspectable evidence and an identifiable attempt. Require zero unauthorized dispatches or budget overruns.
- Record why each task stalled or reopened. Interview the professor after tasks three and ten. Ask which decisions still required a private message and what evidence they did not trust.

## Decisions for review

Start with descriptive analysis and reproducibility checks on public or synthetic data. Choose the first shared artifact destination after observing the professor's existing workflow. Keep human acceptance for scientific decisions during the pilot. Decide which low-risk checks can auto-close only after measuring disagreement with reviewers.
