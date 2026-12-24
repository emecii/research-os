# How we run a Research OS product cycle

## Attention check for every product cycle

Apply [Protect researcher attention](design.md#protect-researcher-attention). The PM identifies the decision that needs a human. UX counts required actions before useful work. Engineering automates reversible preparation. QA verifies that people can correct the default, recover their work and control disclosure. Record the before and after in the release review.

## Decision for the pilot

Use a lead, a UX owner, a developer, a simulated researcher and an independent release reviewer. A small team can combine the lead and developer roles. Keep release review separate. Run bounded parallel work against the same acceptance test and merge after the independent check. Use GitHub for code, reviews and CI. Keep project data and provider credentials out of issues.

The local pilot now uses Paperclip for the issue queue and gstack review guides for four Codex roles. The table reflects repository metadata on December 23, 2026. We have not independently tested project performance claims. Stars measure visibility, not quality.

| Repository | Approximate stars | What we would adopt | When to use it |
| --- | ---: | --- | --- |
| [gstack](https://github.com/garrytan/gstack) | 146k | Different perspectives for design, code review, browser QA and release evidence | Start with a bounded review of one change in an isolated checkout. |
| [Paperclip](https://github.com/paperclipai/paperclip) | 124k | Assigned goals, reporting relationships, budgets and approvals across agents | Trial it separately if multiple long-running workers need a shared queue and spending limits. |
| [MetaGPT](https://github.com/FoundationAgents/MetaGPT) | 72k | Explicit deliverables between product, architecture and engineering | Useful when a broad idea needs to become a spec and implementation plan. |
| [BMAD Method](https://github.com/bmad-code-org/BMAD-METHOD) | 57k | Role-specific planning, implementation and test artifacts | Use for a larger release that needs requirements traceability. |

The first cycle used a separate local Paperclip instance and an isolated gstack installation. Compare the next two cycles with the original manual workflow. Measure escaped defects, user questions, cost, time to accepted evidence and manual interventions before installing a permanent orchestrator. Review third-party permissions, dependencies and licenses first. Do not give an unattended agent production credentials.

## Operating loop

1. **Product lead** picks a single user outcome and defines a failure case. Track abandoned attempts and time to first useful result. Compare the same task with a repository, README and chat.
2. **UX owner** records the first click, points of confusion and recovery at phone and desktop widths. Include keyboard navigation and a disconnected runner.
3. **Developer** owns a bounded file set and adds a regression check that fails before the fix. Keep release artifacts separate from local transcripts and secrets.
4. **Researcher simulation** uses two disposable identities, a pinned runner and public inputs. Change a live input before replay. Try an incorrect conclusion as well as a correct one. Record when an agent or participant is simulated.
5. **Release supervisor** independently checks permissions, recovery, evidence completeness and rollback. The lead integrates changes, reruns the checks and publishes only the approved scope. A privacy leak or inability to reproduce the advertised result stops release.

## Next sprint

- Professor and student on separate machines, with no coaching. Measure which actions need explanation, whether the original question can be resumed, and whether the professor challenges a planted mistake.
- Offer CPU-only participation without asking for an agent subscription. Verify no provider calls and no external execution grant.
- Add an explicit retention and deletion path with a lab contact. Include backups and shared evidence in the explanation.
- Rehearse recovery on a separate host and measure peak expected demand before considering a public lab. See [release gates](launch-readiness.md).

## Local team runbook

The team runs on the operator’s Mac. [Open Paperclip](http://127.0.0.1:3100/RES/issues) on that machine. The service is bound to loopback and starts at login. It is separate from the shared Research OS pilot. Only trusted local users should have access. The Mac must be awake for work to run.

Create a new task in **Research OS pilot**. Provide the outcome, permitted files, an acceptance test and any constraints. Set it to **Todo** and assign **Product lead**, **UX designer**, **Developer** or **QA reviewer**. Use **Backlog** for ideas that should not run. Assignments can use the signed-in Codex subscription. There is no model polling timer. One attempt per ticket is intentional. Open a new task with the previous task ID for a revision or a retry.

Each role uses its own checkout. The developer can draft local edits. The other roles run read-only. The wrapper supplies the relevant gstack role guide, uses a fresh Codex execution, and hands the result to the local board for review. The role checkouts have no push remote. A human must review proposed changes and decide whether to integrate or release them. Do not put lab tokens, transcripts or private datasets in tickets. The board stores prompts and reports locally. Logical checkout separation does not isolate a malicious process from the operator account.

Check the service with `paperclipai service status`. Pause it with `paperclipai service stop` and resume with `paperclipai service start`. The operator’s private team directory contains the role checkouts, the gstack installation, the worker adapter, reports and board identifiers. No live credentials belong in Git. Verify a clean checkout and its revision before assigning changes. Keep any developer diff for review when updating the checkout.
