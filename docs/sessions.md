# Research sessions and handoffs

Use separate lab accounts. Each participant needs Python 3.11+ and their chosen CLI signed in on their own machine. Use only public or synthetic data in this pilot.

1. As professor, open **Research sessions → New research**. Choose Codex and a model available to your account. Ask it to show why the first four odd numbers sum to a square. Select **Start research**.
2. Choose **Connect agent**, download the runner from your lab, and **Generate session key**. Run the displayed command in the download folder. Paste the key at the terminal prompt. Leave the terminal open. A queued question waits for that runner.
3. Use **Add file** for notes or data. Choose **Delegate**, select just the messages and files to share, and specify the next question and success criteria. For example, ask for a proof for every positive integer with a base case and induction step.
4. Choose **Generate brief**. Edit research.md and review the selected transcript and files before publishing. Editing the brief does not redact the attachments. Choose the intended collaborator or explicitly allow project members, then **Publish task**.
5. As collaborator, open **Shared with me → Continue research**. Select Claude, enter a prompt, **Start branch**, then connect your own runner as in step 2. The branch starts with the pinned brief, selected transcript and files. Later edits to the original session do not change this checkpoint.
6. Choose **Submit contribution**. Summarize the result and select files for review. The professor can **Review contribution**, ask for changes or accept. Accepted files retain provenance and the original workspace is preserved.

## Desktop and report views

On a Mac with the [desktop app](../desktop/README.md), leave **Start on this Mac** enabled when creating a session. The native prompt authorizes chat access. Experiments and autonomy require separate selections. In a browser, use **Connect agent** to start the foreground or login companion instead.

Completed experiment loops open on **Report**. Check the finding, limitations and linked runs. The last run can show an inline table for small CSV files with a nonnegative numeric second column. **Full agent response** preserves the original wording. **Download Markdown** exports the report and **Conversation** returns to the underlying discussion. Older answers are excerpted without another provider call.

## Boundaries

Each provider receives the session prompt, bounded history and text workspace, including files omitted from a subsequent handoff. Check generated answers for sensitive excerpts before sharing. Session privacy is enforced between lab accounts. Lab administrators with database or backup access can read stored data. Checkpoint hashes identify content and do not establish correctness.

The runner invokes a fresh tool-disabled CLI turn with reconstructed context. It does not transfer provider login state or reproduce native IDE state. Use the separate [desktop companion and Docker experiment flow](experiments.md) for Python runs. Text files only. The foreground command watches for up to one hour or 20 turns. Disconnect to revoke the session key. Generating another replaces the previous key. Provider usage is charged to the signed-in participant. Project call caps are not currency budgets.

For an offline browser test run `PYTHONPATH=. python checks/session_ui.py` with Playwright and Chrome. For an opt-in test that consumes both subscriptions on a temporary board run `PYTHONPATH=. python checks/real_handoff.py`. The browser ships local KaTeX 0.19.1 and markdown-it 15.2.0 bundles. See [licenses](client-licenses.txt).
