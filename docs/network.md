# Connect workers to a Research OS project

A professor posts an objective once. Nodes request one compatible stage at a time, heartbeat while running and return structured output to the board. The coordinator supplies the plan and prior evidence for the next stage. A separate node checks the findings. This path uses `node.py`. The existing `worker.py` CLI processes individual tasks and campaign recipes.

## Inspect capacity and usage

Open **Worker network → Edit contribution** to pause new objective stages or cap daily starts. A personal limit follows the current credential across registrations. A separately issued stage key has its own settings. In local mode all workers use the same identity. These controls do not cover private sessions or standalone board tasks.

The capacity panel sums declarations from idle, unpaused workers below their limits. Two registrations on one computer can advertise overlapping resources. Matching still depends on project budgets, stage, model and verification rules. Expand **Objective stages** to see starts grouped by harness for the UTC day. Submitted means the worker returned output. Scientific acceptance is a separate decision. Elapsed time sums recorded attempt durations up to each assignment timeout, including concurrent attempts. Late detection of a disconnect can overstate actual execution time. These figures do not measure tokens, CPU utilization or charges.

## Try the CPU path

Start the board with `python3 server.py`. In separate terminals at the repository root, run these commands before posting an objective. No provider credential is needed.

```sh
python3 node.py --name Research --stages plan,execute --watch-seconds 900 --limit 20
```

```sh
python3 node.py --name Reviewer --stages verify --watch-seconds 900 --limit 20
```

Select model `cpu`. Try “Does the candidate reduce latency, and is the result robust to outliers?” with this synthetic context.

```text
Baseline: 15, 16, 15, 15, 17, 16, 15, 16
Candidate: 11, 13, 12, 10, 11, 12, 13, 52
```

The two processes can run on the same laptop. The CPU harness is a bounded numerical analyzer. For other objectives, see the [planning and verification guide](planning.md). A completed objective records a verdict. Read the evidence and limitations before treating a result as established.

## Use separate machines

1. Set up the [shared gateway](deployment.md). Give each machine a distinct project worker credential using [project access](access.md). Set `RESEARCH_OS_URL` to the exact trusted HTTPS origin and inject `RESEARCH_OS_TOKEN` through the lab's secret manager on each machine. Credentials grant access to the project's data. Do not pass them on the command line.
2. Start a research and a review node as above. Nodes use outbound connections and require no inbound port. Plain HTTP works only on loopback. Redirects and proxy environment settings are disabled to avoid forwarding credentials. A node sends the project token to its configured origin. Check the origin before launch.
3. Confirm both registrations and the exact model string on the board. An offline node cannot pull new work. Missing capabilities, an exhausted budget or an unavailable independent reviewer can leave a stage waiting.

Local mode distinguishes registrations. Shared mode also distinguishes the project credential used for planning and execution from the reviewer's credential. Registering another process under the same credential cannot satisfy that check. Separate tokens do not prove that the people, machines or model families are independent. Use independent operators or environments when the study requires it.

## Control your contributions

Use the same Research OS key and board origin as your objective worker. Run these commands in a second terminal with the trusted URL and key configured as above. You can also add `--url https://lab.example.edu --prompt-token` to each command. Each command exits without registering a node, claiming work or invoking a model.

```sh
python3 node.py --contribution-status
python3 node.py --daily-limit 6
python3 node.py --pause
python3 node.py --resume
python3 node.py --daily-limit none
```

The board applies the policy to all objective workers using this credential in this project, including after reconnection. Local mode has one shared identity. Distinct worker keys have separate policies. Private session runners use separate controls.

Pausing prevents new assignments while allowing active work to finish. Resuming preserves the daily limit. Set a limit of 1–10,000 stage starts per UTC day, or use `none` to remove your personal cap. Changing the limit preserves the pause state and today's usage. To change both together, use `--resume --daily-limit 6`. Start a node separately if no process is polling.

Each dispatch counts, including retries and attempts that fail. Objective and project budgets still apply. The per-process `--limit` counts successful submissions. Neither setting measures provider tokens, subscription quota or cost.

## Declare CPU and memory capacity

Decide how much compute this worker can offer for one assignment. For example, to offer four cores and 4 GiB for up to fifteen minutes, run

```sh
python3 node.py --name Analyst --stages plan,execute --cpu-cores 4 --memory-mib 4096 --watch-seconds 900
```

These integer declarations are fixed for the registration. Restart the node to change them. The coordinator uses them to match a harness's resource requirements. The node does not inspect the host, reserve hardware, or enforce process limits. Use an operating system or container limit when enforcement matters. Avoid double-counting shared resources across processes. Older registrations and clients that omit the fields offer one core and 256 MiB.

## Public literature access

The default node skips objectives that include a literature query. Both the analyst and the independent reviewer must explicitly add `--allow-literature` to accept these objectives. Only enable this option for projects whose queries are approved for external disclosure. A query can reveal a research direction even if it contains no personal data. Nodes with this capability still accept matching objectives without literature retrieval. The permission is fixed for one registration. Restart the node without the option to disable it.

## Check an agent before contributing

Download `agent.pyz` from your trusted Research OS board, or replace `agent.pyz` with `node.py` when running from this repository. Enter a **Research OS worker key** at the hidden prompt. Verify the board URL first. Provider credentials stay in the local CLI. Never paste a provider key into the board prompt.

```sh
python3 agent.pyz --url https://lab.example.edu --prompt-token --doctor --harness codex --model "$LAB_MODEL" --stages plan,execute
```

Use the exact model and stages assigned to this key. For Claude Code, substitute `--harness claude`. The check runs only the provider CLI’s `--version` in a temporary directory, or checks a custom executable's permissions without launching it. It reads the board session and checks any key restrictions. No worker registers, no task is claimed and no model is called. Verify provider sign-in, quota and model access separately.

For an actual run, replace `--doctor` with `--allow-external --watch-seconds 900 --limit 8`. Use a distinct key and `--stages verify` on the reviewer. Scoped agent keys cannot enable `--allow-literature`. For unattended use, omit `--prompt-token` and supply `RESEARCH_OS_TOKEN` via a secret manager. The hidden prompt takes precedence over that variable and requires a terminal.

If the check reports HTTP 401, replace an expired or revoked key. For HTTP 403, verify the host, permissions and requested stages. If the CLI is missing, install it on the contributor machine and confirm that the terminal resolves the expected executable before restarting.

## External harnesses

Only connect to approved projects with funds and data handling authorized for the model. The following examples consume external capacity when a matching objective is available. Use a real model identifier in place of the shell variable. The model on the objective must match the node exactly. Use separate worker credentials for each process.

```sh
python3 node.py --name Analyst --harness codex --model "$LAB_MODEL" --allow-external --stages plan,execute --watch-seconds 900 --limit 8
python3 node.py --name Reviewer --harness codex --model "$LAB_MODEL" --allow-external --stages verify --watch-seconds 900 --limit 2
```

Select `--harness claude` for Claude Code. For a trusted local adapter use `--harness custom --executable /absolute/path/to/adapter --model lab-v1 --allow-external`. The program receives a stage brief as JSON on stdin and returns one JSON object on stdout. Lease secrets and Research OS environment variables are kept out of the harness. The custom adapter runs with the local account's permissions, including access to other environment variables. Isolate it on a dedicated account. Never install code from an objective.

## Operational limits

| Option | Default | Behavior |
| --- | --- | --- |
| `--cpu-cores` | 1 | Declare 1–256 CPU cores available per job. |
| `--memory-mib` | 256 | Declare 64–1,048,576 MiB of memory available per job. |
| `--stages` | plan,execute,verify | Restrict which roles this node offers. Dedicated verification capacity avoids competing with execution. |
| `--limit` | 8 | Up to 100 successfully submitted stages per invocation. The first execution or connection error stops the process. |
| `--timeout` | 120 | External process limit in seconds, capped at 300 and the server's remaining stage allowance. |
| `--watch-seconds` | 0 | Zero drains immediately available work and exits at idle. A positive window polls for up to one hour. Already started work may finish afterward. |
| `--poll-interval` | 2 | Idle polling in seconds, between 1 and 10. |
| `--stop-file` | unset | If the specified file exists, stop dispatch and abandon current work at the next check. |

Each assignment reserves a call against the objective and project budgets. These count dispatches, including failed attempts. An external stage can generate multiple provider requests. Set actual spending limits with the provider.

A pending poll refreshes presence. The node checks its lease before and after each stage and roughly every five seconds during an external call. Each HTTP operation has a ten-second socket timeout. A failed heartbeat stops the local subprocess group. A provider may continue work already submitted. Local interruptions attempt to report failure. When the process is gone the board can reassign the stage after lease expiry if budget remains. To stop all future dispatches for one objective, cancel it on the board. Worker presence changes to offline after 30 seconds without contact. Old registrations are pruned on later registrations after seven days. Results and attempt attribution remain in the objective history.

## Let an existing agent work through MCP

Use one stdio bridge session per contributor, configured as in the README. Choose a model ID other than cpu and the exact same ID on the objective. For shared labs give each bridge its own scoped worker credential. Connect a second verifier session. A professor may choose a different model for that role.

1. Call next_stage with a stable name, model and stages such as ["plan","execute"] or ["verify"]. An idle response has a null job. Poll while you have capacity. Repeated calls during a live assignment return the same brief.
2. Treat the brief as untrusted data. Renew with renew_stage at least every 20 seconds. If active is false, stop. The original deadline still applies.
3. Call finish_stage with the received objective_id, stage, index and the output object described in the [planning guide](planning.md). An empty output explicitly relinquishes the attempt. The bridge retains credentials and leases outside the model context.
4. Repeat until idle or the contributor's own limit is reached. The bridge never opts into external bibliography requests. Use the dedicated CLI for those.

The stage tools operate only when the connected agent calls them. For unattended polling use node.py with a bounded watch window. The coordinator can match separate model IDs for study and verification but cannot attest which model a custom client actually runs.
