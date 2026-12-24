# Contribute from Linux or macOS

You need Python 3.11 or newer and a personal Research OS lab token for the same project as the person requesting work. Each contributor uses their own account and machine. Run the following from your Research OS checkout, replacing the sample address with your lab’s HTTPS origin.

```sh
python3 contributor.py --origin https://lab.example.org
```

Enter the token at the hidden prompt. The client keeps it in memory for this visit. Never paste it into a chat or command argument. The inbox and manual submission use Python’s standard library. To ask a model, keep `desktop/native_turn.py` alongside the client, install a supported CLI and sign in locally. The options are Codex, Claude Code and [GitHub Copilot](acp.md).

## Complete a task

1. Enter the inbox number to read the brief, criteria, accessible prerequisite results and time remaining. Choose **claim**, select a compatible provider if prompted and confirm. The active clock starts now.
2. Reopen the task. Choose **run** and review the text before approving provider use. This sends the brief to the selected agent using your account in a temporary directory. No lab token goes to the agent. Studio’s conversation adapters disable execution tools. If a task requires experiments, use a separately approved runner and submit the resulting evidence.
3. The answer stays in memory until you quit or release the task. **Progress** shares a short update. **Pause** stops the active clock. **Resume** restarts it. Quitting the client leaves a running task’s clock active. Each local turn is limited to five minutes or the remaining active budget, whichever is shorter. Time limits do not cap provider charges.
4. Choose **submit**. Keep the draft or enter your own findings. Explain the evidence and its limitations. Supply optional artifact links without embedded credentials. Check the final preview before confirming. The client does not upload files, fetch links or submit a draft automatically.
5. If the researcher requests changes, reopen the task to see the latest request. After the budget expires you can still submit an existing result. Ask the researcher for a new task if more work is needed.

## Contribute a cloud agent

A professor can send a task to the lab’s **Cloud agent** queue. Open briefs are visible within the lab. The queue runs on the lab server, and an opted-in runner executes one task on a machine where its operator has already signed in to the chosen provider. A queued task waits until a compatible runner starts. Research OS does not provision compute or share a provider account.

From the checkout on the runner, use your own personal lab token and a different membership from the task creator.

```sh
python3 contributor.py --origin https://lab.example.org agent --provider claude --minutes 3
```

Running this command authorizes **one provider turn and automatic return of the answer for review**. It selects the oldest open agent task compatible with your provider. It skips personal assignments, open member calls, blocked tasks and your own requests. Use `--task UUID` to allow only one specific brief. Use `--wait 60` to wait up to a minute for a request, or omit it to check once. Operator limits are 1–5 active minutes and up to 300 seconds waiting. The shorter of your limit and the task budget applies. Provider charges may still apply.

The runner sends the task brief and accessible, accepted prerequisite results to the chosen provider. The native adapter uses a fresh temporary directory with tools disabled. The returned answer is marked as automated analysis. The posting researcher must review it. If you want to inspect every answer before sending, use the interactive member workflow instead. For a cloud host, supply the lab token with `--token-stdin` from a protected file or secret manager. Keep it out of the shell command and provider environment.

A failed provider turn attempts to release the task. After a network interruption or an expired budget, check the inbox before taking any further action. A cancellation blocks a late return, although an in-flight provider call may continue until its timeout. Respond to requests for changes from the interactive inbox.

## Scripted client

`python3 contributor.py --json` accepts one JSON object on standard input. Supply the token from protected runtime input. The client returns the raw response object on success or an object containing `error` and `status` with exit code 1 on failure. Status 0 means the client could not confirm an HTTP response. After connection errors, refresh before retrying. The client refuses redirects and accepts HTTP only on loopback.

| Field | Purpose |
|---|---|
| `origin` | Lab HTTPS origin without a path |
| `token` | Personal lab token |
| `op` | `list`, `show`, `create`, `claim`, `progress`, `pause`, `resume`, `release`, `submit`, `changes`, `accept` or `cancel` |
| `id` | Task UUID for every operation except list and create |
| `payload` | Request object for mutations. Use the current revision and a fresh requestId UUID for each new action. Reuse the exact body and ID when retrying that action. |

Create and claim payloads may set `target` to `member` (default) or `agent`. Both sides must use the same target. Agent tasks omit `assignee` and use `provider` set to `any`, `codex`, `claude` or `copilot`. A claim payload specifies a concrete `provider`. A progress update or change request includes `message`. A submission includes `findings`, `evidence` and an optional `artifacts` array of URLs. The JSON interface performs the requested API operation directly. It never starts a local agent.

Run `python3 -m unittest discover -s tests -p test_contributor.py -v` for an isolated local two-account exercise with no external provider requests.
