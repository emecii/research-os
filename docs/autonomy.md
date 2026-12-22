# Autonomous experiment loops

An owner approves one question, a set of inputs and a budget. A connected runner asks its model for a Python experiment, runs the proposal in the [Docker sandbox](experiments.md), returns a receipt and asks the model to inspect it. The next decision can refine the experiment or write a report. Only the session owner can start another loop.

## Try the example

1. Open **Research sessions → New research**. Choose a model available through your CLI. Leave the opening question blank. An existing idle session works too.
2. Choose **Connect agent** and download the current agent.pyz. Choose the macOS companion or terminal, enable Docker and **Allow autonomous experiments within approved budgets**. Prepare the pinned image, generate a new key and run the displayed command. Reinstall an older companion to use this feature.
3. Choose **Plan experiments → Use example**. Review the goal, success criteria and selected files. The loop sends the goal, criteria, selected inputs, prior decision summaries and results to the provider. It starts with no other chat history. Each container gets the approved files and the proposed script. Include any needed prior work explicitly.
4. Review the limits, check the approval box and select **Approve and start**. The example compares midpoint integration at two resolutions. The model may choose a different experiment within the approved scope. Use public or synthetic data and a trusted runner.
5. Use **Stop loop** to withdraw permission. **View history** shows proposals, run links, budgets, timestamps and the report. Download the history and individual run records for the full scripts, inputs, outputs and hashes. Review the evidence before delegating or publishing. A completed report is the agent's assessment of the criteria.

## Budget rules

| Approved limit | Range | How it is enforced |
| --- | --- | --- |
| Model calls | 2–12 | One call is reserved on each model lease. A new proposal must leave at least one call for inspection. The project's daily cap and concurrency still apply. |
| Python runs | 1–8 | A run is charged when its immutable snapshot is queued. Failed and cancelled attempts consume their reservations. Only one run can be pending. |
| Elapsed seconds | 30–3,600 | Starts at approval, including offline time. No new jobs or results are accepted after expiry. Expiry is recorded on the next board or runner request. |

Each experiment is limited to 1 CPU, 256 MiB and up to 20 seconds, with no external network or host mounts. The runner enforces a local timeout and checks cancellation during execution. Termination can lag a stop request until the next heartbeat or process timeout. Hosted providers may continue processing an already dispatched request. Calls count CLI turns, not tokens, provider-internal retries or dollars. Model usage is billed to the contributor's account.

A nonzero Python exit with a receipt can inform a corrected experiment. Invalid decisions, lost leases and missing sandbox receipts stop the loop. The server rejects late results. Restarting after a terminal state requires fresh approval. The downloaded history contains excerpts and digests. Keep it as private as the inputs.

## Validation

Run `PYTHONPATH=. python3 checks/loop_ui.py` with Playwright and Chrome for a simulated decision cycle. For an opt-in test on a temporary board, run `PYTHONPATH=. python3 checks/real_loop.py` on a logged-in Mac with the Docker image ready and Codex signed in. This installs a temporary login service, allows up to three CLI calls and two experiments, checks the CSV against independently computed sums and removes the service.
