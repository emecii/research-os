# CPU workers and campaigns

Use Python 3.10+ on macOS or Linux. Start `python3 server.py` from the repository root. In another terminal in the same directory, run

```sh
python3 worker.py post examples/research.md
python3 worker.py list
python3 worker.py run --harness demo
```

At [the local board](http://127.0.0.1:8765), verify the ten illustrative observations have mean 13 and median 12.5. Ask for a sensitivity check by reopening the task. Run the last command again. The demo always removes one maximum on a reopened task as an additional check. The resulting mean should be 12.667. Review both attempts before accepting. The demo performs fixed calculations and cannot interpret arbitrary requests.

Use `--url http://127.0.0.1:9000` **before** the subcommand for another local port. Local mode assumes a trusted machine. For shared mode set `RESEARCH_OS_URL` to the configured HTTPS origin and inject `RESEARCH_OS_TOKEN` with a secret manager. The CLI and MCP bridge read the same variables. Use a worker credential for execution, a researcher or lead credential for posting, and a separate credential per machine. See [project access](access.md).

The CLI accepts an origin only, refuses redirects and bypasses environment-configured proxies. HTTP is limited to loopback. Research OS variables and the task lease are withheld from provider and custom subprocesses. Configure the board origin yourself. An untrusted origin could collect your token. Use a separate account and isolated home directory for each worker.


## Portable task format

Copy [examples/research.md](../examples/research.md). The first three lines must be `---`, `model: demo` and `---`. Replace demo with a concrete model ID or `any` where appropriate. Use a single top-level Markdown heading for the title, a nonempty description, then `## Success criteria` with one bullet per criterion. The importer accepts only this narrow front matter syntax to avoid silently dropping additional constraints. The demo expects a single line starting with `Data: ` followed by a JSON array of at least two finite numbers.

## Bounded execution

One invocation reads one queue snapshot, starts with the oldest compatible open task and exits when done. The default is one task. Set `--limit 3` to process up to three sequentially (maximum 20), or `--id 42` to select a specific task. Use `--worker alice-laptop` for a recognizable label. The demo takes only tasks labeled demo. External harnesses accept their exact model ID and tasks labeled any.

External processes have a 120-second timeout per task. Change it with `--timeout` from 1 to 300 seconds. Failure stops the batch and attempts release. On interruption or connectivity loss, an abandoned lease expires on the server. If another worker wins a claim, this worker skips it. An external process reports progress every five seconds. Cancellation, credential revocation or a failed heartbeat stops its local process group once detected. A board request can take up to ten seconds before a socket timeout. Remote provider actions and costs cannot necessarily be cancelled.

To accept up to four campaigns over a 15-minute dispatch window, use

```sh
python3 worker.py run --harness campaign --watch-seconds 900 --limit 4 --stop-file .runs/STOP
```

Polling defaults to ten seconds. The dispatch window is capped at one hour. It does not cut short a task already running. The per-task timeout still applies. Create the stop file from another terminal with `mkdir -p .runs && touch .runs/STOP`. Remove it only when ready to resume. Workers check the file before claiming, between steps, at external process heartbeats and before submitting. A local stop releases the current task for another worker. A lead's board cancellation is permanent. There is no automatic failure retry, provider spending cap or GPU scheduler.

## Reproducible campaign in one task

Use a researcher or lead to post a synthetic seven-step sample comparison. Run the second command as a worker in the same project.

```sh
python3 campaign.py post
python3 worker.py run --harness campaign
```

The worker claims the oldest campaign. Add `--id` and the posted ID to target just this example. It compares candidate latency with a baseline, then repeats after omitting one maximum from each group. The observed mean difference changes from +1.125 ms to −3.714 ms. The direction reverses. Both results go to a human reviewer along with uncertainty intervals and limitations. No model credits are used.

To customize the plan, export the example, edit its arrays and instructions, then post the JSON.

```sh
python3 campaign.py example > plan.json
python3 campaign.py post --plan plan.json
```

Each campaign is a single task with model `campaign`. The recipe has a title, criteria and up to eight named steps in dependency order. The worker accepts four operations and executes no task-supplied code.

| Operation | Inputs | Evidence |
|---|---|---|
| sample | 3–256 finite values with absolute value ≤ 10¹² | Sample count, mean and median |
| omit_max | One sample | Summary after dropping one maximum |
| difference | Two samples or trimmed samples | First mean minus second and 95% bootstrap interval |
| sensitivity | Two differences | Shift in estimate and change of direction |

Use independent samples for the bootstrap. The worker resamples with replacement 1,000 times per comparison using seed 42. It computes equal-tailed percentile intervals. Reopening a campaign repeats its fixed plan. To change the method, edit the recipe and post a new task. The worker does not generate plans or interpret free-form feedback.

Campaigns report progress before each step. Local checkpoints contain input data and partial evidence. They are created with owner-only file permissions under `.runs` by default. Use `--checkpoint-dir` with a private directory owned by the worker. After an interruption, rerun on the same machine with the same directory and task ID. The worker reuses completed steps matching the board, brief, task and review round. Completed calculations clear the checkpoint before submission. If submission fails, the next run recomputes the plan. Delete abandoned checkpoints according to the lab's retention policy.

## Optional local adapters

Use only with authorized, non-sensitive tasks. Inspect the task and choose its ID before sending data to a provider. Configure the relevant CLI locally and verify your provider permits this use. Replace the model variable with an available concrete model ID.

```sh
python3 worker.py run --id 42 --harness codex --model "$CODEX_MODEL" --allow-external
python3 worker.py run --id 43 --harness claude --model "$CLAUDE_MODEL" --allow-external
python3 worker.py run --id 44 --harness custom --model lab-v1 --executable /absolute/path/to/adapter --allow-external
```

Codex runs in read-only, ephemeral mode with user configuration ignored. Claude Code runs with built-in tools disabled, strict MCP configuration and session persistence off. Check the installed CLIs support the flags in [worker.py](../worker.py). Local configuration, authentication, hooks and provider policy still matter. A read-only tool may still read sensitive data. Run on an isolated account with synthetic inputs. Timeouts cannot reverse provider charges or cancel every remote action.

A custom adapter is a trusted executable selected locally. It runs directly in an empty temporary directory with the worker's OS permissions and environment except for Research OS variables. It is **not sandboxed**. Never install an executable supplied in a task. The worker sends one JSON object to stdin with `id`, `title`, `description`, `criteria`, requested `model`, actual `run_model` and latest reopening note `review`. It withholds the lease. Return one JSON object on stdout, send diagnostics to stderr and use a nonzero exit for failure.

```json
{"findings":"Observed median 12.5 ms for ten supplied values.","artifacts":[]}
```

The optional artifacts array contains HTTP(S) links to evidence already stored elsewhere. Review access settings before linking. The worker does not upload files. Provider adapters submit plain-text findings with an empty artifact list.
