# Research sessions and handoffs

Use separate lab accounts. Each participant needs Python 3.11+ and their chosen CLI signed in on their own machine. Use only public or synthetic data in this pilot.

1. As professor, open **Research sessions → New research**. Choose Codex and a model available to your account. Ask it to show why the first four odd numbers sum to a square. Select **Start research**.
2. Choose **Connect agent**, download the runner from your lab, and **Generate session key**. Run the displayed command in the download folder. Paste the key at the terminal prompt. Leave the terminal open. A queued question waits for that runner.
3. Use **Add file** for notes or data. Choose **Delegate**, select just the messages and files to share, and specify the next question and success criteria. For example, ask for a proof for every positive integer with a base case and induction step.
4. Choose **Generate brief**. Edit research.md and review the selected transcript and files before publishing. Editing the brief does not redact the attachments. Choose the intended collaborator or explicitly allow project members, then **Publish task**.
5. As collaborator, open **Shared with me → Continue research**. Select Claude, enter a prompt, **Start branch**, then connect your own runner as in step 2. The branch starts with the pinned brief, selected transcript and files. Later edits to the original session do not change this checkpoint.
6. Choose **Submit contribution**. Summarize the result and select files for review. The professor can **Review contribution**, ask for changes or accept. Accepted files retain provenance and the original workspace is preserved.

## Importing a conversation

Choose **Import session** and select a local Codex rollout or Claude Code session JSONL. The browser reads the file locally, skips tool events and reasoning blocks, and displays recognized conversation text. Review each selection for sensitive content, including material quoted in a reply. Text may include abandoned branches or prior instructions. Nothing is selected by default. The importer does not recover a native thread or sync later changes.

The preview accepts one file up to 64 MiB, with local search across recognized messages, eight per page. Select up to 79 messages so there is room for a follow-up. A Codex ID suggests a local date folder and checks the session ID or filename. It cannot access another computer or retrieve a remote session. **Mask local paths** is a convenience for common Unix paths. Review the text for other identifying details and secrets. Each selected message can contain up to 64,000 characters, with 120,000 total. A first follow-up shares the 80-message, 128,000-character context budget. The API also limits requests to 512 KiB. Start a new session with a smaller selection if needed. Original authorship is unverified. Imported messages carry a source label, and normal conversation, delegation and file-sharing rules apply after import.

## Turn a discussion into assignments

On a saved message, choose **Delegate from here**. Highlight a passage first to use just those words. You can also open **Delegate → Choose tasks from conversation** and switch between messages. Numbered Markdown task headings such as `## Task 1 — Literature search` take priority. Each task keeps its nested lists, tables and deliverables up to the next peer or higher heading. Without numbered task headings, the picker looks for top-level lists or heading sections. It offers a whole message for unstructured prose. It makes no provider call and does not infer dependencies.

Select up to 12 tasks across messages. Choose **Review tasks**, edit the brief and success criteria, and assign each to a lab member. **Anyone in the project** makes that task available to the entire project. **Add context from another message** lets you edit an excerpt before appending it. **Preview research.md** shows exactly the text included in that task. No source transcript or workspace files are attached automatically. Use the original single-task flow for file attachments.

Publishing creates all reviewed handoffs together. Each recipient chooses **Shared with me → Continue research** to start their own branch. This action does not start anyone's agent or consume their compute.

Check **Delegated** in the original session or **Sent by you** across sessions. A collaborator starting a branch counts as pickup. Starting your own copy does not. A contributor can choose **Share progress** to send a note to the sender. The next ordinary agent turn gets a status snapshot of up to 20 recent handoffs, excluding private branch conversations and progress notes.

## Desktop and report views

On a Mac with the [desktop app](../desktop/README.md), leave **Start on this Mac** enabled when creating a session. The native prompt authorizes chat access. Experiments and autonomy require separate selections. In a browser, use **Connect agent** to start the foreground or login companion instead.

Completed experiment loops open on **Report**. Check the finding, limitations and linked runs. The last run can show an inline table for small CSV files with a nonnegative numeric second column. **Full agent response** preserves the original wording. **Download Markdown** exports the report and **Conversation** returns to the underlying discussion. Older answers are excerpted without another provider call.

## Boundaries

Each provider receives the session prompt, bounded history and text workspace, including files omitted from a subsequent handoff. Check generated answers for sensitive excerpts before sharing. Session privacy is enforced between lab accounts. Lab administrators with database or backup access can read stored data. Checkpoint hashes identify content and do not establish correctness.

The runner invokes a fresh tool-disabled CLI turn with reconstructed context. It does not transfer provider login state or reproduce native IDE state. Use the separate [desktop companion and Docker experiment flow](experiments.md) for Python runs. Text files only. The foreground command watches for up to one hour or 20 turns. Disconnect to revoke the session key. Generating another replaces the previous key. Provider usage is charged to the signed-in participant. Project call caps are not currency budgets.

For an offline browser test run `PYTHONPATH=. python checks/session_ui.py` with Playwright and Chrome. For an opt-in test that consumes both subscriptions on a temporary board run `PYTHONPATH=. python checks/real_handoff.py`. The browser ships local KaTeX 0.19.1 and markdown-it 15.2.0 bundles. See [licenses](client-licenses.txt).

## Find a recent conversation

Choose **Import session → Choose session folder**. On Mac use **Command–Shift–G** in the folder chooser to open `~/.codex/sessions/` or `~/.claude/projects/`. A date or project subfolder also works. The browser can label this permission “Upload”. The app reads bounded excerpts locally for up to 100 recently modified conversations and searches all recognized IDs. It skips subagent folders. Pick a single file instead if you prefer narrower access.

Search by title or ID. Untitled conversations use the provider, date and ID until you explicitly choose **Show first messages**. Avoid showing those previews on a shared screen. Choose **Forget folder** to discard the listing. After you open a chat, only checked messages are included in a saved session. Review the selected text for quoted private information before continuing.

## Coordinate a research plan

A new lab member can try **Practice a handoff** on the empty sessions screen. The sample opens the real planning controls with fictional recipients. Finishing practice discards the edits. No session, agent call or assignment is created.

For a real plan, select a message with numbered task headings. Choose **Delegate from here → Review tasks**. Use **All in parallel**, **One at a time**, or expand each task in **Execution order** to choose its prerequisites. Dependencies refer to tasks in this batch. For example, start paper discovery, conference verification and technical reports together. Make task 4 wait for tasks 1, 2 and 3. Make task 5 wait for task 4. Assign collaborators, check each brief and publish.

A collaborator can read a waiting brief. They can start a branch only after the sender accepts every required contribution. A submission or a request for changes leaves the task waiting. When accepting, the sender can write a separate summary for the listed downstream recipients. Leave it blank to release only the acceptance status. The first acceptance fixes this release for all subsequent branches. Reviewers should exclude private notes, quotations and file contents that are inappropriate for the recipients.

The next collaborator starts with the approved information in `prerequisites.md`. Original submissions, private feedback and artifacts are not automatically forwarded. Only direct prerequisites are included. The original session receives task IDs, unmet prerequisites and readiness on its next ordinary agent turn. Approval never starts a collaborator’s agent or spends their budget.
