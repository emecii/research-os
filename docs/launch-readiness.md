# Research OS launch decision

**Recommendation on December 23, 2026 — keep research workspaces invite-only.** The [public demo](https://107.170.16.15/?demo=1) uses synthetic data and a simulated handoff. It exercises a review decision without granting access to a lab. Keep the walkthrough separate from real lab projects. A public listing should say how to obtain access, which features require a local provider subscription, and which platforms the team has actually tested.

## Release rehearsal

From the repository root, use a disposable Python environment with the server dependencies and HTTP client.

```sh
python3 -m pip install -r requirements-server.in httpx
PYTHONPATH=. python3 checks/launch_readiness.py
```

The drill exercises the ASGI gateway in process with temporary SQLite databases. It creates two labs, imports synthetic Codex messages into an idle Claude workspace, delegates an edited brief and opens a Codex branch. It checks that a private marker stays out of the recipient’s view, another project sees no assignment, and the scoped runner cannot browse sessions. It restores a snapshot, rotates authorized member keys, revokes the other lab's test identity, and checks that the old keys stop working while the original owners retain their messages and files. No real credentials, provider calls or external network are needed.

A pass covers these fixtures only. Also run [the browser import test](../checks/import_ui.py), [the collaboration test](../checks/delegation_ui.py) and [the live container isolation checks](experiments.md#developer-checks). Record skipped tests separately. The rehearsal does not establish real-world provider compatibility, end-user consent, production backup security, or capacity.

## Public access blockers

| Area | Evidence at review | Evidence needed to open access |
| --- | --- | --- |
| First visit | [Account provisioning](access.md) requires an operator and one token per person. A new visitor cannot sign themselves into a fresh lab. | The synthetic example works without lab access. Define a support and invitation path for new labs. A recipient can recover access without losing their workspace. Provide a support route. |
| Imported research | [Import](../static/session-import.js) lets users edit selected text. A reply can still quote excluded material. [Access notes](access.md) describe plaintext SQLite data. Server and backup operators can read it. | Explain who receives data before the first save and before provider execution. Give users a retention period, a deletion or support process, and an explicit description of copies in shared briefs and backups. Test with a harmless private marker paraphrased inside a selected answer. |
| Mac distribution | The [gateway](../gateway.py) limits the [Mac preview](../desktop/README.md) to the configured pilot host with an archive. The app has an ad hoc signature. | For public Mac distribution, verify Developer ID signing, notarization and a clean downloaded install on each supported architecture. Otherwise launch a browser-only path with the Mac preview visibly limited to invited testers. |
| Compute and consent | The [CPU sandbox](../sandbox_run.py) limits resources and disables container networking. The [execution guide](experiments.md) scopes it to trusted participants. Local subscriptions bear the cost. | Keep execution within trusted labs. Before broader dispatch, require a contributor-approved scope, show who pays, test cancellation and budget exhaustion, and obtain a separate isolation review. Keep arbitrary visitor jobs off personal devices. |
| Hosting and recovery | [Deployment](deployment.md) assumes one trusted host and one SQLite writer. A healthy gateway only confirms a readable database. | Record a restore rehearsal on an isolated host, backup protection, access logs that omit credentials and bodies, rate limits, a load test for the expected audience, storage alerts, and a named rollback owner. |
| Research outcome | The [roadmap](ROADMAP.md) distinguishes one-machine checks from independent lab adoption. | Two people on separate machines complete a handoff without coaching. The recipient checks the evidence and the professor catches a planted error before acceptance. Record failures, time, questions, provider use and comparison with a repository plus README. |

### Restore without losing ownership

Follow [the shared-lab restore procedure](deployment.md#restore-a-shared-lab). Before opening restored traffic, reconcile the snapshot with an independently maintained list of **currently authorized** people. A snapshot may predate an offboarding. Revoke departed people and old workers. For each still-authorized owner, use `rotate-member` on the existing credential ID with an approved lifetime. This invalidates the old key and its scoped agents while preserving the identity used by private sessions. Reissuing the same display name creates a different ID. Do not rotate an unknown or expired identity until the operator verifies that access should resume. Verify all old keys fail before admitting users. See [credential operations](../lab_access.py).

## Research rehearsal

[Run the two-person exercise](../checks/sol_lab.py) with local Chrome and the pinned Docker image already available. With two simulated people, the professor sent a design to the researcher, who ran 2,000 seeded paired Gaussian trials of 51 measurements, replacing the first k values with +15. The table reports mean absolute error relative to zero. The median won as soon as one measurement was replaced in this test grid. This result depends on the sample size and one-sided replacement model.

| Replacements | Sample mean | Sample median |
| ---: | ---: | ---: |
| 0 | 0.112745 | 0.138866 |
| 1 | 0.296800 | 0.141669 |
| 5 | 1.469193 | 0.183900 |
| 10 | 2.940006 | 0.323155 |

The researcher changed the live input to +30, replayed the saved +15 input exactly and returned the CSV and frozen evidence for acceptance. Both roles used one physical Mac. No model provider was contacted. The simulation demonstrates replay, not independent replication or human adoption.

## After those gates

Recent-session search, richer report graphics and a harness marketplace can wait. The launch story should show one imported result, one carefully scoped delegation, one reproducible check and one review decision. Use a synthetic case or obtain explicit permission for every shared artifact.
