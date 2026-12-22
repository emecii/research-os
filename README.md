# Research OS

An internal research board for delegating CPU tasks to local workers and reviewing evidence. The first release runs on one trusted machine. Use synthetic or public data only.

[Product requirements](docs/PRD.md) · [Architecture and pilot guide](docs/design.md) · [Worker contract](docs/worker.md) · [Milestones](https://github.com/emecii/research-os/milestones)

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

![Professor review of a synthetic CPU task](docs/board.png)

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

The default database is research.db in the working directory. Use --db to separate sessions. There is no login or isolation between local users. Do not expose the port through a tunnel or shared network. Artifact references are links. File uploads, distributed scheduling, campaign budgets and harness installation are future milestones.
