# Research OS

An internal research board for delegating CPU tasks to local workers and reviewing evidence. Choose a local demo or an authenticated shared lab. This pilot supports CPU research on public or synthetic data.

[Product requirements](docs/PRD.md) · [Architecture and pilot guide](docs/design.md) · [Worker contract](docs/worker.md) · [Milestones](https://github.com/emecii/research-os/milestones)

## Start here

Run `python3 server.py` and open [Research OS](http://127.0.0.1:8765). Choose **New task → Compare two samples now**. Enter 4, 5, 6 as baseline and 1, 2, 20 as candidate. Review the change in direction after omitting each maximum. No provider call is involved. The inline comparison records the completed steps together after computation.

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

This dispatch window accepts up to four matching campaigns. The example completes seven dependent operations and returns both estimates for review. The [recipe format and limits](docs/worker.md) cover checkpoint recovery, cancellation and custom inputs. Workers execute a predefined plan. Generating novel plans and enforcing provider cost budgets remain open work.

## Connect an agent

For local Codex, Claude Code and trusted custom programs, see the [worker guide](docs/worker.md). External processes require explicit opt-in and may incur costs. No subscription pooling or provider credentials are required for the demo.

For an MCP client, install the optional dependency in an isolated environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Configure a stdio server using the absolute path to `.venv/bin/python` as the command and the absolute path to `agent_bridge.py` as its sole argument. Keep the board running. Set RESEARCH_OS_PORT for a non-default port. The bridge offers list_tasks, post_task, claim_task, report_progress, release_task and submit_findings. Review decisions remain in the browser. Treat task text and evidence URLs as untrusted input.

## Verify

```sh
python3 -m unittest discover -s tests -v
# Include the optional MCP stdio round trip after installing the dependency
.venv/bin/python -m unittest discover -s tests -v
```

Local mode uses research.db by default. Pass --db to isolate sessions. Use the Evidence tab for project files. [Export accepted results](docs/deployment.md#evidence-archive) to a ZIP or explicitly publish to an approved private GitHub repository. GPU workloads, a public harness exchange and persistent agent identities remain outside this release.
