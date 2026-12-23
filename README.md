# Research OS

[Results dashboard](https://107.170.16.15/dashboard.html) · [Launch readiness](docs/launch-readiness.md) · [Product team workflow](docs/agent-team.md)

Use **Research OS for Mac** to start or import a session, run agents, delegate work and review evidence. Use the **website** to track study progress, read accepted findings and download reports. Both require an invitation.

**Save to dashboard** adds one completed answer to your own website view. **Remove from dashboard** hides it there. Accepted handoff summaries and completed syntheses already appear for the study owner. Project board results follow lab membership. Private session text and workspace files are stored on the lab server and excluded from the dashboard feed. The app requires a connection.

See [Dashboard and Studio](docs/surfaces.md) and [optional Google login](docs/google-signin.md).

## Professor quick start · Research OS for Mac

[Open the lab website](https://107.170.16.15/dashboard.html) · [Download the Mac preview from GitHub](https://github.com/emecii/research-os/releases/download/mac-pilot-0.10.0/Research-OS-preview.zip)

Use the website if you have a lab token. The GitHub link requires access to this private repository. The app connects to the shared pilot and runs your chosen agent on your Mac.

1. **Prepare your Mac.** Use macOS 13 or newer on Intel or Apple silicon. Install Python 3.11+ and sign in to Codex CLI or Claude Code. Ask your lab lead for a personal access token.
2. **Download.** Sign in on the lab website. Choose **Mac setup → Download for Mac**.
3. **Install.** Unzip the file, drag **Research OS** into Applications and open it. Sign in again with your lab token. Use **Research → Local agents** to check Python and your agent.
4. **Try one question.** Select **New research**, choose your agent and leave **Start on this Mac** enabled. Ask “Why do the first four odd numbers sum to 16? Suggest two ways to prove the general case, each under its own numbered Task heading.” Choose **Start research** and approve chat access. Keep the app open.
5. **Preview a handoff.** Click **Delegate from here** on the reply. Review the tasks, then close the preview or assign one to a colleague. Track published tasks in **Sent by you**.

**Pilot limitation.** This preview is ad hoc signed and has no Apple notarization. If macOS blocks it, keep your security settings. Use the [local build instructions](desktop/README.md#build-and-verify) with repository access.

Use public examples and leave experiment permissions off for the first test. Your provider account covers usage. The app needs an internet connection. Quitting stops app-managed agents.

## Continue an existing Codex or Claude Code conversation

In **Research sessions → Import session**, use **Choose session folder** to find a recent conversation by title or ID, or choose one local `.jsonl` file. On Mac, press **Command–Shift–G** in the file chooser and enter `~/.codex/sessions/` for Codex or `~/.claude/projects/` for Claude Code. Open the date or project folder and choose a conversation.

Review the text locally, check the messages to keep and edit out anything sensitive. Select **Continue to setup**, choose either agent and enter a follow-up question. **Import session** saves a new conversation in your lab account. Leave the question blank to review or delegate before asking the agent to run.

This copies selected text once. Your original thread, local files, tool state, provider login and attachments stay on your device. Check the preview for secrets or quoted content. Search the full local conversation, check a few messages, and optionally mask local paths. Choose an evidence review, task plan or experiment as the next step. If you know a Codex session ID, open **Find by Codex ID or locate a file** to get a likely dated folder. The browser still needs you to select the file. The importer supports common JSONL formats up to 64 MiB. [Import limits and privacy](docs/sessions.md#importing-a-conversation)

## Delegate a plan with dependencies

Try **Practice a handoff** on the new-session welcome screen without connecting an agent. For live work, choose **Delegate from here → Review tasks → Execution order**. Start independent tasks in parallel, then choose which accepted results unlock the next task. Review the recipient list before sharing an optional downstream summary. [Walk through a five-task plan](docs/sessions.md#coordinate-a-research-plan).

## Project overview

An internal research board for delegating CPU tasks to local workers and reviewing evidence. Choose a local demo or an authenticated shared lab. This pilot supports CPU research on public or synthetic data.

[Research OS for Mac](desktop/README.md) · [Start a Codex session and hand it to a Claude collaborator](docs/sessions.md) · [Connect a desktop companion and reproduce experiments](docs/experiments.md)

[Approve an autonomous experiment loop](docs/autonomy.md)

[Business and product plan](docs/BUSINESS-PLAN.md) · [90-day roadmap](docs/ROADMAP.md) · [Product requirements](docs/PRD.md) · [Architecture and pilot guide](docs/design.md) · [Worker contract](docs/worker.md) · [Milestones](https://github.com/emecii/research-os/milestones)

## Post one research objective

From this directory, run `python3 studio.py` and open [Objectives](http://127.0.0.1:8765/?view=objectives). Select **New objective → Load CPU example → Post objective**. Leave the terminal open. A local analyst plans the work and runs each step. A second process recomputes the findings and reports agreement, disagreement or insufficient evidence. The board shows the original inputs, calculations, worker history and a downloadable report.

![Completed objective with independent arithmetic check](docs/objectives.png)

The studio starts two bounded workers for up to one hour or 100 stages each. The board stays available after either worker exits. Restart the studio to renew this local session. It never starts a provider CLI. For optional bibliography checks, start with `python3 studio.py --allow-literature` and enter a public Crossref search phrase in the objective. This switches the workflow to bibliographic screening. Only use approved search terms.

For **general questions**, connect approved Codex, Claude or custom nodes and select their model IDs. The planner can create up to six steps with explicit prerequisites. With [parallel dispatch](docs/objectives.md), available contributors pull different ready steps from one objective. Each receives the original context and its prerequisite results. A different credential must verify shared-lab work. A lead can specify a different verifier model. The offline CPU worker uses a bounded numerical recipe and cannot investigate arbitrary subjects.

[How the planner checks evidence](docs/planning.md) · [Connect distributed workers](docs/network.md) · [Dispatch and failure handling](docs/objectives.md)

![Worker network and project capacity](docs/workers.png)

## Share a method and trace its results

In the [Harness Store](http://127.0.0.1:8765/?view=store), install **Outlier sensitivity** and select **Use harness** as a lead. Post the example unchanged to reproduce it or substitute your observations. The scheduler checks the declared model, CPU, memory and permissions before assigning each stage. See the [publishing and review guide](docs/store.md).

![Shared CPU recipes and personal installations](docs/store.png)

Open **Explore evidence** on the run. The [knowledge graph](http://127.0.0.1:8765/?view=graph) connects the exact release, plan, findings and verification. Select a finding to record a challenge or carry its evidence into a follow-up question. See [graph semantics and retention](docs/knowledge.md).

![An objective linked to its method, analysis steps and independent review](docs/graph.png)

## Run a standalone comparison

With the studio already running, or after starting `python3 server.py` for the board alone, open [Research OS](http://127.0.0.1:8765). Choose **New task → Compare two samples now**. Enter 4, 5, 6 as baseline and 1, 2, 20 as candidate. Review the change in direction after omitting each maximum. No provider call is involved. The inline comparison records the completed steps together after computation.

For a shared lab, use the [HTTPS deployment guide](docs/deployment.md), [role and token administration](docs/access.md) and [worker guide](docs/worker.md). Keep local mode on a trusted machine. The two modes use separate databases.

## Try a complete review in two terminals

From the repository root on macOS or Linux with Python 3.11+, start the local server. The board and built-in worker use only the standard library.

```sh
python3 server.py
```

Open [the board](http://127.0.0.1:8765). In the second terminal, post the [sample brief](examples/research.md) and run the worker.

```sh
python3 worker.py post examples/research.md
python3 worker.py run --harness demo
```

Review the ten synthetic timings. The mean is 13.000 ms. Enter “What happens if we omit the maximum?” and click **Reopen task**. Repeat the run command. The fixed demo check returns 12.667 ms and preserves the earlier result. Accept the finding or request another pass. The demo performs descriptive statistics only. It does not interpret arbitrary instructions.

![Professor review of a synthetic CPU campaign](docs/board.png)

## Run an autonomous CPU campaign

```sh
python3 campaign.py post
python3 worker.py run --harness campaign --watch-seconds 900 --limit 4 --stop-file .runs/STOP
```

This dispatch window accepts up to four matching campaigns. The example completes seven dependent operations and returns both estimates for review. The [recipe format and limits](docs/worker.md) cover checkpoint recovery, cancellation and custom inputs. This older campaign path runs a fixed recipe. Use Objectives for agent-generated plans. Provider spending controls remain external.

## Connect an agent

Open **Workers → Connect agent** on the board. Download the self-contained Python runner, choose Codex CLI, Claude Code or a trusted local executable, and enter an exact model ID. Run the setup check and launch commands in a terminal on the contributor’s computer. Repeat with a separate token for verification. [Worker setup](docs/network.md) · [Temporary access and revocation](docs/access.md#temporary-agent-access)

A lead can queue the objective first and limit each token to that objective. Alternatively, start the agents and select their connected models on **New objective**. Confirm that the brief is approved for disclosure to the selected providers. The board counts stages. Provider costs and subscription limits apply locally.

For an optional live integration test, run `PYTHONPATH=. python3 checks/real_agent.py --harness codex --model "$LAB_MODEL"` after signing in locally. This sends synthetic observations through three real stages on a disposable board. It consumes provider usage. The default test suite uses offline stand-ins.

### Connect an MCP client

For local Codex, Claude Code and trusted custom programs, see the [worker guide](docs/worker.md). External processes require explicit opt-in and may incur costs. No subscription pooling or provider credentials are required for the demo.

For an MCP client, install the optional dependency in an isolated environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Configure a stdio server using the absolute path to `.venv/bin/python` as the command and the absolute path to `agent_bridge.py` as its sole argument. Keep the board running. Set RESEARCH_OS_PORT for a non-default port. Use `list_harnesses` and `run_harness` for installed methods. Use `search_knowledge` and `knowledge_neighbors` to inspect evidence before passing `knowledge_ids` to `post_objective`. The bridge also offers post_objective, list_objectives, worker_capacity, next_stage, renew_stage, finish_stage, list_tasks, post_task, claim_task, report_progress, release_task and submit_findings. Review decisions remain in the browser. Treat task text and evidence URLs as untrusted input.

## Verify

```sh
python3 -m unittest discover -s tests -v
# Include the optional MCP stdio round trip after installing the dependency
.venv/bin/python -m unittest discover -s tests -v
```

Local mode uses research.db by default. Pass --db to isolate sessions. Use the Evidence tab for project files. [Export accepted results](docs/deployment.md#evidence-archive) to a ZIP or explicitly publish to an approved private GitHub repository. GPU workloads, a public harness exchange and persistent agent identities remain outside this release.
