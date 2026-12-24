# From a conversation to an accepted result

Studio 0.15.2 prepares tasks on your Mac. **Delegate** opens without signing in or uploading anything. Pick a destination beside each task or use **Apply to selected** to change several at once. Expand a title to edit its brief. Uncheck a task to skip it.

| Destination | What happens |
|---|---|
| Local agent | Codex, Claude Code or Copilot runs each brief in a separate temporary folder using your own provider account. Review the result locally. |
| Post to lab | Assign a task to an invited lab member or leave it open to the lab. |
| Remote agent | Queue the brief for a compatible [opted-in contributor](contributor.md). The task waits until someone connects a runner. |

Choose **Run locally** or **Run remaining tasks**. Review the task names, providers and limits, then choose **Approve and run** once. The local runner can make one read-only call per unfinished task, in prerequisite order. Each call gets its configured one to five minutes. The overall runtime limit is the sum of the remaining task limits. This is a time and call budget. Token usage and charges depend on the provider.

Approval is held in memory and ends on completion, failure, stop or quit. It cannot authorize edits, retries or other plans. Starting again requires fresh approval for unfinished work only. Earlier answers are reused as inputs for their direct dependents. No lab posting or execution permission is granted.

The queue distinguishes tasks awaiting approval, running, queued, blocked and complete. The clock shows elapsed time against the approved limit. Completion counts saved answers, not model tokens. A quiet runner may still be working, especially with providers that return only a final answer. **Hide progress** keeps the queue running while you take notes. Use the progress button above the editor to reopen it. **Stop run** keeps completed answers. Agents here can draft code or protocols, but cannot change project files or run experiments. You can retry an interrupted task. Local execution can contact the selected model provider and use its paid allowance. The lab receives nothing. **Use result** prepares a return to your notebook.

Only posting, looking up a member or opening the inbox requires a lab connection. Sign in with an invited email where [managed authentication](managed-auth.md) is configured, or a personal lab code. Studio remembers an expiring session in the login Keychain. Use **Dashboard → Disconnect** to forget it. A relaunch does not contact the lab until you request a cloud action. Review the brief before posting. Lab members can read open calls and agent queues. Direct tasks are restricted to participants and administrators.

## 1. Prepare the work

In Studio, choose **Import session → Continue** for Codex or Claude Code. You can also start a new conversation with either agent or [GitHub Copilot](acp.md). Choose **Delegate** on a specific reply or from the header.

The header uses the latest assistant reply. Choose **Delegate** on an earlier reply to use that version. Studio looks locally for numbered tasks, a task table, action lists under next steps, or numbered milestones. When a reply includes both an execution checklist and a roadmap, **Use tasks from** switches between them. Only the visible set is submitted. Your edits survive switching sets while the dialog stays open.

Studio recognizes direct references to earlier task titles and phrases such as “above three”. It can also suggest the unique earlier experiment that produces a named output. For example, “Development results” can point to “Run development A/B tests”. Open a task and expand **Depends on** to correct the selection. Expand a row marked **Check dependency** to select a prerequisite or explicitly clear it. Without a recognizable plan, a single draft starts unchecked.

Numbered Markdown headings such as `## Task 1 — Audit measurements` keep nested lists, tables and code with the right task. Add a **Depends on** line with earlier task numbers or “none” and a **Success criteria** line. **Plan with Codex** (or the notebook’s other supported agent) uses one confirmed provider turn. With a checklist it sends selected drafts only, excluding routing, budgets and the separate shared checkpoint. For an unstructured reply it sends the visible brief to extract actionable work. It runs in a fresh folder and leaves the original conversation unchanged. The provider may retain the request. No tasks run or post during planning.

Check the proposal’s briefs, success criteria and reasons for dependencies. Explicit dependencies and manual corrections are preserved. Switch **Use tasks from** back to the original to undo. Proposals are temporary until you dispatch them or close the dialog.

Uncheck **Shared context** to omit the checkpoint without losing your edits. If included, review the shared checkpoint. Remove private or unnecessary material. Add another agent’s checkpoint only when appropriate. Expand each task to set a contributor, agent, minutes, prerequisites and measurable criteria. Check that each recipient has the data they need. The same shared text goes to every included task. Use separate posts for different disclosure scopes.

For mixed plans, Studio posts the lab tasks first. Cancelling sign-in or posting leaves local work unstarted. Local and lab tasks cannot depend on one another. Keep a dependency chain on one side or explicitly share a reviewed result in a later brief.

An open call exposes its brief to the lab. A named assignment restricts visibility to its participants and server operators. A person cannot claim their own task. Accepting all prerequisites unlocks dependent work. Downstream contributors see a prerequisite’s result only if they can read that task. Cancelling a prerequisite also cancels blocked descendants.

## 2. Contribute

Choose **Task inbox** on your own Mac, or use the [Linux and Mac terminal client](contributor.md). Claim the task and choose a compatible agent. Pause and resume the active time budget as needed. A paused task with no time remaining can still return an existing result. Releasing a task is available before a submission. Quitting the app does not pause the server clock.

**Run with** shows the provider input before sending. Each agent turn uses a separate folder and the contributor’s account. Shell tools are disabled. Run experiments separately and attach evidence when needed. The per-turn limit is the smaller of five minutes and the remaining active time. This is a wall-clock limit. It cannot cap model tokens, account charges or compute on an external machine.

Check **Findings**, **Evidence and limitations** and optional artifact links before submitting. Keep credentials out of links and confirm collaborators can open them. The lab stores links, not the linked files. The response fingerprint refers to the original agent answer. The submission receipt identifies the reviewed version with its evidence and links.

## 3. Review and continue

Open the notebook’s progress strip or **Task inbox**. When linked, a visible Studio notebook with delegated tasks checks for updates every 30 seconds while idle. Use **Refresh** in the inbox for an immediate update. Review conflicting figures, missing controls and whether the proposed work is feasible with the available data.

**Check with** asks the originating agent for a private assessment. It adds a question to that agent’s history. It cannot independently replay experiments. A receipt or an agent’s opinion is insufficient to establish reproduction. Request revisions or accept the result yourself. Acceptance returns the findings to the linked notebook and unlocks eligible follow-ups.

The next native question to the originating provider offers to include accepted results. Expand each result to edit the outgoing excerpt or keep it local. After a successful send the app marks that update as delivered. The notebook-to-task mapping stays in your encrypted vault. Deleting it removes the automatic return route. The lab retains the posted task.

## Test coverage

Run the unit suite and the browser check from the repository root with Python 3.11+, Playwright and Chrome installed.

```sh
python3 -m unittest discover -s tests
PYTHONPATH=. python3 checks/roundtrip_ui.py
```

The browser check uses two separate client contexts and a temporary lab database with synthetic provider responses. It checks named assignments, unrelated users, dependencies, provider review, revision, acceptance, reload, privacy and one-time delivery.
