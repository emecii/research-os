# Local CPU worker

Use Python 3.10+ on macOS or Linux. Start `python3 server.py` from the repository root. In another terminal in the same directory, run

```sh
python3 worker.py post examples/research.md
python3 worker.py list
python3 worker.py run --harness demo
```

At [the local board](http://127.0.0.1:8765), verify the ten illustrative observations have mean 13 and median 12.5. Ask for a sensitivity check by reopening the task. Run the last command again. The demo always removes one maximum on a reopened task as an additional check. The resulting mean should be 12.667. Review both attempts before accepting. The demo performs fixed calculations and cannot interpret arbitrary requests.

Use `--url http://127.0.0.1:9000` **before** the subcommand for another local port. Keep the API local. The pilot has no authentication and assumes all local users and tasks are trusted.

## Portable task format

Copy [examples/research.md](../examples/research.md). The first three lines must be `---`, `model: demo` and `---`. Replace demo with a concrete model ID or `any` where appropriate. Use a single top-level Markdown heading for the title, a nonempty description, then `## Success criteria` with one bullet per criterion. The importer accepts only this narrow front matter syntax to avoid silently dropping additional constraints. The demo expects a single line starting with `Data: ` followed by a JSON array of at least two finite numbers.

## Bounded execution

One invocation reads one queue snapshot, starts with the oldest compatible open task and exits when done. The default is one task. Set `--limit 3` to process up to three sequentially (maximum 20), or `--id 42` to select a specific task. Use `--worker alice-laptop` for a recognizable label. The demo takes only tasks labeled demo. External harnesses accept their exact model ID and tasks labeled any.

External processes have a 120-second timeout per task. Change it with `--timeout` from 1 to 300 seconds. Failure stops the batch and attempts release. On interruption or connectivity loss, an abandoned lease expires on the server. A competing claim can stop a batch. Inspect `list` before retrying. No background polling, GPU scheduling, token accounting or billing cap is provided.

## Optional local adapters

Use only with authorized, non-sensitive tasks. Inspect the task and choose its ID before sending data to a provider. Configure the relevant CLI locally and verify your provider permits this use. Replace the model variable with an available concrete model ID.

```sh
python3 worker.py run --id 42 --harness codex --model "$CODEX_MODEL" --allow-external
python3 worker.py run --id 43 --harness claude --model "$CLAUDE_MODEL" --allow-external
python3 worker.py run --id 44 --harness custom --model lab-v1 --executable /absolute/path/to/adapter --allow-external
```

Codex runs in read-only, ephemeral mode with user configuration ignored. Claude Code runs with built-in tools disabled, strict MCP configuration and session persistence off. Check the installed CLIs support the flags in [worker.py](../worker.py). Local configuration, authentication, hooks and provider policy still matter. A read-only tool may still read sensitive data. Run on an isolated account with synthetic inputs. Timeouts cannot reverse provider charges or cancel every remote action.

A custom adapter is a trusted executable selected locally. It runs directly in an empty temporary directory with the worker's environment and OS permissions. It is **not sandboxed**. Never install an executable supplied in a task. The worker sends one JSON object to stdin with `id`, `title`, `description`, `criteria`, requested `model`, actual `run_model` and latest reopening note `review`. It withholds the lease. Return one JSON object on stdout, send diagnostics to stderr and use a nonzero exit for failure.

```json
{"findings":"Observed median 12.5 ms for ten supplied values.","artifacts":[]}
```

The optional artifacts array contains HTTP(S) links to evidence already stored elsewhere. Review access settings before linking. The worker does not upload files. Provider adapters submit plain-text findings with an empty artifact list.
