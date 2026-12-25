# When Autopilot asks for a decision

In Studio, choose **Delegate**, select local tasks, and turn on **Autopilot**. Optionally enable **Expert Council** before starting. Review the providers and total time once. Keep the Mac awake for continuous local work. Closing the window leaves the app running. Sleep suspends local work and the approved deadline keeps advancing. After an interruption, reopen Studio before expiry to recover eligible unfinished work. **Pause Autopilot** ends the approval.

## Remember the comparison

Open **Research settings → Research decisions**. A short instruction such as “Approve K vs K+V only” records the comparison for this notebook. Select **Prior conversation** when carrying over an instruction from another conversation. The date shown is when you recorded it. Studio can also recognize explicit comparison instructions in your own local user turns. It ignores imported conversations, agent output, private notes and provisional reuse decisions. It does not search other chats or notebooks.

When you delegate, Studio checks drafts against this scope. A simple list such as “Implement K+P, K+V and K+C” becomes “Implement K+V”. Review the change beside the task. More complex mismatches need an edit or a separate draft. Conflicting shared context is deselected. A saved comparison never grants a new budget or automatically starts a run. To change it deliberately, use “Replace previous scope with K vs K+P only”. Keep experiment limits in the brief and review the native approval.

The comparison check recognizes common English phrases and named variants. It cannot determine whether code really implements the intended intervention. It is a planning aid. Existing answers stay unchanged. Open Research decisions to review earlier differences and draft a scoped replacement. A replacement is a standalone draft with the old answer excluded. Check its prerequisites before dispatch.

## Respond to a flagged answer

A decision brief appears above the live queue. If you hide progress, the bar above the composer shows the decision count. Select it to see the concern, affected tasks, answer and reviews. When the run stops, the same decisions appear at the top of Local tasks.

**Keep on hold** excludes the answer from downstream tasks. Choose **Reconsider** to revisit it. **Allow this answer as input** permits provisional use within the plan. Independent work may already be running. If the previous approval has ended, choose **Resume Autopilot** to approve the remaining queue. Decision history records your choice separately from the council recommendation.

## What happens next

| Observation | Studio response |
| --- | --- |
| Routine answer or usable negative result | Save it as reported and advance the approved queue. |
| Recognized transient failure | Retry the interrupted read-only task once within the remaining time. |
| Conflicting evidence or a blocking methodological concern | Request optional expert review. With the council off, ask you. |
| Decision about access, scope, or cost | Hold dependent tasks for you and continue independent work. An expert cannot extend the grant. |
| Malformed review, unresolved challenge, or interrupted review | Keep the answer and require your judgment before reuse. |

The provider is asked to mark each answer READY, REVIEW, or HUMAN. Local rules also recognize common blockers in plain text. This routing is heuristic. Actual authority comes from the Mac's saved approval for the exact plan, provider, prerequisites, turn limits and deadline. A model's output cannot grant tool permissions, run an experiment, publish anything or introduce another provider.

## What the council sees

Studio requests up to three fresh read-only turns with the **same provider you approved for that task**. Method checks controls and criteria, evidence checks support for claims, and challenge looks for alternative explanations. Each receives the task title, brief, success criteria and reported answer. The app excludes unrelated notes, session IDs and other reviewers' responses. Content quoted in the answer itself is visible. Calls run sequentially within the same deadline and use the provider account.

Ordinarily all three must support proceeding. If every objection asks only to recalculate percentages, Studio can check matching labeled counts against the approved brief using integer arithmetic. Missing or inconsistent rows stay on hold. A successful check establishes only arithmetic consistency. A request for additional authority ends review early. Agreement permits provisional reuse only. The finding remains unverified. Open **Local tasks** to inspect the saved reasons. **Allow this answer as input** permits reuse of that answer. It grants no additional resources.

## Reproduce the checks

Run `node checks/autopilot_test.js`, `node checks/decisions_test.js` and `PYTHONPATH=. python checks/roundtrip_ui.py` to check routing, scope memory and the review UI. The separate opt-in smoke check uses Swift, Node, Python 3.11 or later and three signed-in Codex turns on macOS. From the repository root run

```sh
BENCH_LIVE_COUNCIL=1 PYTHON=.venv/bin/python node checks/council_live.js
```

The fixture uses [Study 03](../bench/study03/results.json) Weekly scores. Research OS had lower sMAPE and slightly higher MASE than Codex. The first smoke run used three distinct Codex sessions and took 11.92 seconds for the reviews. All three recommended provisional use subject to confirming matched series and horizon. This exercises the native grant and prompts, CLI adapter, and JavaScript decision resolver outside the GUI. It is separate from the mixed-provider [Study 04 benchmark](../bench/PROTOCOL-04.md) and contributes no scores to it.

## Check recovery

After building the app locally, run `bash checks/autopilot_live.sh --simulate-wake` on macOS to exercise sleep notifications, a synthetic interrupted child, wake and one bounded retry. The default `bash checks/autopilot_live.sh` uses a real signed-in Claude Code turn with an illustrative forecasting exercise. Both checks run a disposable build with an isolated encrypted fixture. Neither opens your notebook. The second check starts from a saved mid-dispatch state. It checks preservation of the first answer, completion of the second while hidden, and removal of the grant.

A plan protects work managed inside Studio. Existing terminal sessions remain under their own CLI's control. For continuous execution with the lid closed, use an already connected always-on worker via explicit remote delegation. No private notebook, provider login or local job automatically moves to that machine.

## Recover a task that needs project files

If Codex reports a missing workspace, source files or write access, Studio holds the response and offers **Resume in isolated workspace**. Independent work can continue. After the run finishes, select only the files needed to implement the task. With local discovery enabled, Studio starts the picker in the original Codex project when it can locate it. Include a short specification if project conventions matter. The limit is 12 files and 100,000 bytes. Review their contents for private information. Credential checks cannot detect every secret.

**Prepare draft** authorizes a fresh Codex turn for the saved brief, criteria, comparison and selected source text. The limit is the smaller of five minutes and the task's time allowance. No previous approval is extended. The provider receives no other notebook messages or automatic prerequisite answers. Codex proposes complete files without shell access. Studio checks fingerprints before and after the turn and writes private, unencrypted copies under the current user's Application Support/Research OS/Recovery folder. The original blocked report stays in the encrypted notebook.

For a flat Python project, optionally enable **Run generated Python tests in offline Docker**. Studio runs new or changed top-level test_*.py modules once under unittest with the pinned local Python image, a ten-second test timeout, no network and no host mounts. There is no host execution fallback. Check the sandbox log and compare input and output through **Show isolated files**. A generated test can repeat the implementation's assumptions. Review and independent verification remain separate. No draft is applied to your project automatically.

## Resume research in the conversation

The action above the composer follows the newest local plan. **Resume research** appears when work can resume or a workspace needs reconnecting. Earlier plans remain available through the task history. It leaves unsent text intact.

- For unfinished work, Studio checks dependencies and asks for a time limit covering the remaining tasks. Completed answers stay saved.
- For a decision that blocks more work, **Review decision** opens the decision brief. Reconnecting a standalone draft never marks it reviewed.
- For an isolated implementation, Studio compares the manifest against the digest in the encrypted notebook and checks both file trees. Missing, modified, linked or extra files invalidate the connection. The last successful check is timestamped. Choose **Check files** to repeat it.
- When an earlier experiment used a program identical to a selected source file, Studio rechecks the saved input and replay receipts locally. A matching script links prior evidence. It cannot establish that the revised draft ran or that the method is sound. Open **Prior run** for the saved report.
- For a completed plan, continue in chat. **Prepare next task** on a reviewed workspace creates an editable follow-up. For a verified historical Bank ledger with no repairs, Studio computes how often the revision changed code or exception class and prepares a failure audit. With no attached workspace, **Plan next tasks** prepares a follow-up from the previous task titles. Check the scope and resources before starting it.

The first follow-up previews the local progress that can accompany your question. The progress summary omits source contents, private paths, logs, notes and task answers. The composer shows additional results before sending. Use **Review** to inspect them or **Keep local** to exclude them. Explicitly selecting a local result for the same conversation needs no second confirmation. A successful send records which conversation received the update. Switching agents gives you a separate editable preview. Chat remains read-only. Resuming a workspace does not start a new model run, publish anything, renew a budget or apply a patch.


## Chat permissions

Open **Research settings → Permissions** to see remembered chats and choose **Ask next time**. The first send to a new conversation asks once. An existing notebook with a prior successful exchange can continue its active conversation after upgrade. Studio checks the thread and workspace and stores the permission with the encrypted notebook. Removing a permission leaves messages intact and forces a fresh decision next time.

Automatic chat permission covers read-only messages. It never approves a different destination, new file access, experiment budget, or lab publication. **Start Autopilot** still presents the providers, queue and time limit before dispatch.
