# Desktop companion and CPU experiments

## Connect once per research session

Use a shared lab account on macOS with Python 3.11 or newer and a signed-in Codex or Claude CLI. Install Docker Desktop for experiments. The terminal runner can also run experiments on Linux with a local Unix socket, cgroup v2 and seccomp. Use only public or synthetic pilot data.

1. In **Research sessions**, open your session and choose **Connect agent**. Select **Desktop companion · macOS**. Enable Docker experiments only if you want scripts queued by this session to run on your machine.
2. Start Docker and run the displayed `docker pull` command once. Research OS uses a pinned Python 3.12 slim Bookworm image and never pulls an alternative automatically.
3. Download **agent.pyz** from your trusted board, generate a companion key and run the displayed command from the download folder. Paste the key at the hidden terminal prompt. Do not put it in a shell command or send it to collaborators.
4. Confirm the connection in the session. Close the terminal. The login agent starts at login and retries network failures with backoff. Use **Check status or uninstall** for the commands specific to this session. **Disconnect** revokes the server credential. Uninstall removes the login agent and local key. Use both to retire a machine.

The Mac stores the key in the login Keychain. The runner and status live under the user's Library/Application Support/Research OS folder. The user LaunchAgent runs while logged in and awake. Each key lasts at most 30 days and expires with its issuing account if earlier. Generate a new key and reinstall to renew or update. Rotating the key disables the previous runner. Provider calls consume the local subscription. No automatic retry of interrupted model turns or running experiments occurs. After loss of a lease, use **Retry** or **Reproduce run**.

## Run and reproduce

Choose **Experiments → New run**. Review a workspace Python script or the built-in example, select only its input files and submit. A disconnected runner leaves work queued. Script execution requires the runner's local experiments flag. Agent messages and files alone cannot start a run.

Scripts read from the working directory and write flat UTF-8 files under `output/`. The standard library is available. Each run gets a disposable, non-root container with no external network, no host directory mounts, a read-only root filesystem, 16 MiB temporary work area, 1 CPU, 256 MiB RAM, 32 processes and 20 seconds. Maximum 19 input files plus script, 64,000 characters each and 128,000 total. Output limits are 8 files totaling 32,000 bytes and 16,000 bytes per log. There is no host execution fallback. Failure or cancellation may leave no artifacts. Cancellation invalidates the receipt immediately and stops the container at the next successful heartbeat check.

Open a finished run and **Download run record** to save the complete JSON including inputs, script, hashes, runtime image, platform, logs and outputs. **Reproduce run** takes the original snapshot even when the live workspace changes. The comparison excludes duration and includes exit code, runtime identity, platform, both logs and all output names, hashes and contents. Seed randomness and avoid timestamps for deterministic runs. Different platforms can yield a mismatch.

**Add to workspace** copies the receipt manifest, script and outputs into the session with the run ID as a prefix. These consume existing workspace limits and become available to future model turns. Select the files to share during delegation. To share exact original inputs after editing them, include the downloaded record or restore the original inputs separately. Review all data before sharing. The server verifies submitted file hashes and records the authenticated runner. A contributor controls their machine, so independently replay important results. This is container isolation for trusted lab users, not a hostile-code evaluation service.

## Developer checks

Run from the repository root with the pinned image present, Chrome and Playwright installed, and a logged-in macOS desktop. The login checks install temporary services and clean them up. They do not call a model.

```sh
RESEARCH_OS_DOCKER_TEST=1 ROS_TEST_LAUNCHD=1 python3 -m unittest discover -s tests
RESEARCH_OS_TEST_DOCKER=1 PYTHONPATH=. python3 checks/experiment_ui.py
PYTHONPATH=. python3 checks/desktop_experiment.py
```
