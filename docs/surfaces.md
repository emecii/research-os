# One study, two views

A professor should be able to answer “What changed, and what can I trust?” from a phone. Work that opens files, spends a subscription, shares evidence or changes a research decision belongs in Studio.

| Research activity | Mac Studio | Cloud dashboard |
|---|---|---|
| Start and continue | Start, import selected messages, choose a model and connect a local tool | No chat or connection controls |
| Plan and coordinate | Review proposed tasks, choose collaborators and track dependencies | Study titles and counts of work underway or in review |
| Run and investigate | Execute with the contributor’s tools and inspect files, logs and reproducibility | No provider controls, live traces or draft outputs |
| Review | Ask for changes, accept a submission and select context to release | Read accepted summaries and their authors |
| Finish and share | Request synthesis or save an individual reply | Read and download reports, inspect accepted sources |

## A professor's first ten minutes

1. Open Research OS for Mac. Check **Studio settings** for local tools and how data is handled. Start a new question or select a few messages from a previous session.
2. Read the answer. If the result is useful on its own, choose **Save to dashboard**. Review it in the website’s **Reports** tab. Removing the saved answer leaves its conversation intact.
3. For collaborative work, choose **Plan research**. Review prerequisites and each collaborator’s brief before publishing. Enable automatic synthesis if a report should follow the final acceptance.
4. Use **In review** on the website to spot studies needing attention. Return to the Mac for the evidence and the decision. Check **Findings** for accepted summaries and **Reports** for the synthesis. Acceptance records a reviewer decision. Reproduction requires separate evidence.

## Who sees what

The website uses a read-only session scoped to a single member. Personal saved answers, accepted handoff summaries and automatic reports appear for the study owner. Existing project board titles, statuses and accepted results are visible to lab members. Saving an answer does not publish it to other members. Removing it cannot recall a downloaded copy. Report text can itself contain sensitive material. The website omits prompts, remaining chat history, drafts, selected attachments, agent credentials, experiment logs and private review comments from the feed.

Execution is local. Persistence is shared. The current Mac app loads the workspace from the lab server, which stores saved messages, selected imports, workspace files, progress and results. Administrators with database access can read them. Provider requests use the Mac's configured tools and accounts. The app needs an internet connection. The standalone loopback server still supports local work without a pilot account.

The next privacy milestone would give Studio a durable, encrypted local workspace, sync only explicitly selected records and keep a queue of offline changes with conflict resolution. That migration requires a recovery and revocation design before moving existing projects.
