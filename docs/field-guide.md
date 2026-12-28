# Research OS field guide

[Start here](../README.md) · [Contribute](../CONTRIBUTING.md)

Run commands from the repository root. The Mac steps below describe current source. The older preview has fewer features.

## Start a notebook on Mac

[Build Studio from source](../desktop/README.md#build-and-verify) on macOS 13 or later.

1. Choose **New research** and pick Codex, Claude Code, GitHub Copilot or offline notes. For an existing project, choose **Import session**, search by title or session ID and click **Continue**. Reopen earlier preview imports this way once to establish their native connection.
2. Ask your next question and choose **Send**. Studio resumes the agent’s saved conversation in its original folder. If Codex already has it open, you can continue in a separate branch. **Research state** shows a local checkpoint, cited files and searchable history.
3. Switch agents in the composer and enter your question. Choose **Review handoff**, check or edit the prepared text, then approve the transfer. The next question resumes the receiving agent’s conversation. Native agent CLIs need Python 3.11+, a signed-in provider account and network access. Local notes work offline.
4. Choose **Share result** on an answer or note. Edit the title and text. **Save for later** keeps a local copy in the encrypted queue. **Send to dashboard** requires a lab login and confirmation. Read it under **Reports**. No other notebook content is sent to the lab.
5. For collaboration, choose **Shared lab** and sign in. Start a shared session or open an existing one. The shared workspace stores its conversations and files on the lab server.

Keep both your login Keychain and the encrypted library safe. Losing the key can make your work unrecoverable. Read the [storage and sync guide](../desktop/README.md), [screen boundaries](surfaces.md) and [optional Google setup](google-signin.md).

## Delegate from the Mac app

Use separate personal credentials in the same lab. Open **Delegate** on a reply with numbered task headings, or use **Plan with Codex** in a connected conversation to propose tasks. Review the shared text and prerequisites. Assign a collaborator or post an open call. Review the recipients carefully before posting.

The collaborator opens **Task inbox** in Studio or the [Linux and Mac contributor client](contributor.md). They claim a task and return findings, evidence and optional artifact links. The requester can ask the original agent to check the proposal, request revisions or accept the result. Approved findings return to the source notebook and can be included once in the next approved agent turn.

See [the complete workflow](studio-delegation.md) and [Copilot setup](acp.md). Cloud dashboard users can download Studio. Provider accounts, private notes and original conversations stay off the lab server unless their contents are explicitly shared.

## Delegate a plan with dependencies

Try **Practice a handoff** on the new-session welcome screen without connecting an agent. For live work, choose **Delegate from here → Review tasks → Execution order**. Start independent tasks in parallel, then choose which accepted results unlock the next task. Review the recipient list before sharing an optional downstream summary. [Walk through a five-task plan](sessions.md#coordinate-a-research-plan).

## Project overview

An internal research board for delegating CPU tasks to local workers and reviewing evidence. Choose a local demo or an authenticated shared lab. Use public or synthetic data for the pilot.

[Research OS for Mac](../desktop/README.md) · [Start a Codex session and hand it to a Claude collaborator](sessions.md) · [Connect a desktop companion and reproduce experiments](experiments.md)

[Approve an autonomous experiment loop](autonomy.md)

[Business and product plan](BUSINESS-PLAN.md) · [90-day roadmap](ROADMAP.md) · [Product requirements](PRD.md) · [Architecture and pilot guide](design.md) · [Worker contract](worker.md) · [Milestones](https://github.com/emecii/research-os/milestones)

## Post one research objective

From this directory, run `python3 studio.py` and open [Objectives](http://127.0.0.1:8765/?view=objectives). Select **New objective → Load CPU example → Post objective**. Leave the terminal open. A local analyst plans the work and runs each step. A second process recomputes the findings and reports agreement, disagreement or insufficient evidence. The board shows the original inputs, calculations, worker history and a downloadable report.

![Completed objective with independent arithmetic check](objectives.png)

The studio starts two bounded workers for up to one hour or 100 stages each. The board stays available after either worker exits. Restart the studio to renew this local session. It never starts a provider CLI. For optional bibliography checks, start with `python3 studio.py --allow-literature` and enter a public Crossref search phrase in the objective. This switches the workflow to bibliographic screening. Only use approved search terms.

For **general questions**, connect approved Codex, Claude or custom nodes and select their model IDs. The planner can create up to six steps with explicit prerequisites. With [parallel dispatch](objectives.md), available contributors pull different ready steps from one objective. Each receives the original context and its prerequisite results. A different credential must verify shared-lab work. A lead can specify a different verifier model. The offline CPU worker uses a bounded numerical recipe and cannot investigate arbitrary subjects.

[How the planner checks evidence](planning.md) · [Connect distributed workers](network.md) · [Dispatch and failure handling](objectives.md)

![Worker network and project capacity](workers.png)

## Share a method and trace its results

In the [Harness Store](http://127.0.0.1:8765/?view=store), install **Outlier sensitivity** and select **Use harness** as a lead. Post the example unchanged to reproduce it or substitute your observations. The scheduler checks the declared model, CPU, memory and permissions before assigning each stage. See the [publishing and review guide](store.md).

![Shared CPU recipes and personal installations](store.png)

Open **Explore evidence** on the run. The [knowledge graph](http://127.0.0.1:8765/?view=graph) connects the exact release, plan, findings and verification. Select a finding to record a challenge or carry its evidence into a follow-up question. See [graph semantics and retention](knowledge.md).

![An objective linked to its method, analysis steps and independent review](graph.png)

## Run a standalone comparison

With the studio already running, or after starting `python3 server.py` for the board alone, open [Research OS](http://127.0.0.1:8765). Choose **New task → Compare two samples now**. Enter 4, 5, 6 as baseline and 1, 2, 20 as candidate. Review the change in direction after omitting each maximum. No provider call is involved. The inline comparison records the completed steps together after computation.

For a shared lab, use the [HTTPS deployment guide](deployment.md), [role and token administration](access.md) and [worker guide](worker.md). Keep local mode on a trusted machine. The two modes use separate databases.

## Try a complete review in two terminals

From the repository root on macOS or Linux with Python 3.11+, start the local server. The board and built-in worker use only the standard library.

```sh
python3 server.py
```

Open [the board](http://127.0.0.1:8765). In the second terminal, post the [sample brief](../examples/research.md) and run the worker.

```sh
python3 worker.py post examples/research.md
python3 worker.py run --harness demo
```

Review the ten synthetic timings. The mean is 13.000 ms. Enter “What happens if we omit the maximum?” and click **Reopen task**. Repeat the run command. The fixed demo check returns 12.667 ms and preserves the earlier result. Accept the finding or request another pass. The demo performs descriptive statistics only. It does not interpret arbitrary instructions.

![Professor review of a synthetic CPU campaign](board.png)

## Run an autonomous CPU campaign

```sh
python3 campaign.py post
python3 worker.py run --harness campaign --watch-seconds 900 --limit 4 --stop-file .runs/STOP
```

This dispatch window accepts up to four matching campaigns. The example completes seven dependent operations and returns both estimates for review. The [recipe format and limits](worker.md) cover checkpoint recovery, cancellation and custom inputs. This older campaign path runs a fixed recipe. Use Objectives for agent-generated plans. Provider spending controls remain external.

## Connect an agent

Open **Workers → Connect agent** on the board. Download the self-contained Python runner, choose Codex CLI, Claude Code or a trusted local executable, and enter an exact model ID. Run the setup check and launch commands in a terminal on the contributor’s computer. Repeat with a separate token for verification. [Worker setup](network.md) · [Temporary access and revocation](access.md#temporary-agent-access)

A lead can queue the objective first and limit each token to that objective. Alternatively, start the agents and select their connected models on **New objective**. Confirm that the brief is approved for disclosure to the selected providers. The board counts stages. Provider costs and subscription limits apply locally.

For an optional live integration test, run `PYTHONPATH=. python3 checks/real_agent.py --harness codex --model "$LAB_MODEL"` after signing in locally. This sends synthetic observations through three real stages on a disposable board. It consumes provider usage. The default test suite uses offline stand-ins.

### Connect an MCP client

For local Codex, Claude Code and trusted custom programs, see the [worker guide](worker.md). External processes require explicit opt-in and may incur costs. No subscription pooling or provider credentials are required for the demo.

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

Local mode uses research.db by default. Pass --db to isolate sessions. Use the Evidence tab for project files. [Export accepted results](deployment.md#evidence-archive) to a ZIP or explicitly publish to an approved private GitHub repository. This guide covers CPU workers.
