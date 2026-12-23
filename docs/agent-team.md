# How we run a Research OS product cycle

## Decision for the pilot

Use a lead, a UX owner, a developer, a simulated researcher and an independent release reviewer. A small team can combine the lead and developer roles. Keep release review separate. Run bounded parallel work against the same acceptance test and merge after the independent check. Use GitHub for code, reviews and CI. Keep project data and provider credentials out of issues.

This cycle used Codex agents directly. We evaluated the following projects by reading their repositories and GitHub metadata on December 23, 2026. We have not deployed them or independently tested their performance claims. Stars measure visibility, not quality.

| Repository | Approximate stars | What we would adopt | When to use it |
| --- | ---: | --- | --- |
| [gstack](https://github.com/garrytan/gstack) | 146k | Different perspectives for design, code review, browser QA and release evidence | Start with a bounded review of one change in an isolated checkout. |
| [Paperclip](https://github.com/paperclipai/paperclip) | 124k | Assigned goals, reporting relationships, budgets and approvals across agents | Trial it separately if multiple long-running workers need a shared queue and spending limits. |
| [MetaGPT](https://github.com/FoundationAgents/MetaGPT) | 72k | Explicit deliverables between product, architecture and engineering | Useful when a broad idea needs to become a spec and implementation plan. |
| [BMAD Method](https://github.com/bmad-code-org/BMAD-METHOD) | 57k | Role-specific planning, implementation and test artifacts | Use for a larger release that needs requirements traceability. |

For the next two cycles use the existing agents and CI. Trial gstack on one synthetic UI regression and Paperclip on one isolated, budgeted project. Measure escaped defects, user questions, cost, time to accepted evidence and manual interventions before installing a permanent orchestrator. Review third-party permissions, dependencies and licenses first. Do not give an unattended agent production credentials.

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
