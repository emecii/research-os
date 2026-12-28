# Research OS for Mac

[Autopilot, Expert Council and recovery after sleep](../docs/autopilot-council.md)

## On this Mac

Open the bundled notebook with **Research → On this Mac** (⌘1). It works without a login or network. The local page cannot connect to external websites. Its dedicated native bridge handles storage, user-initiated model requests and approved publications. The remote lab page has a different bridge with no vault access.

- Start a notebook, add Markdown notes, search, rename or delete a session. Drafts save after a short pause. Wait for **Encrypted on this Mac** before force-quitting. A failed save leaves the unsaved text visible for retry.
- **New research** starts a notebook with Codex, Claude Code, GitHub Copilot or offline notes. A native conversation begins on the first approved send. For existing sessions choose **Import session**, allow discovery, search for a title, project or ID and click **Continue**. Reconnect imports from earlier versions this way once. Studio keeps the existing draft for that source ID.
- **Where you left off** is an editable local preview. **Send** resumes the saved provider ID. It appends your question and the answer to that provider’s history, with its own logging, context limits, compaction and charges. Private notebook notes remain separate. Choose **Add note** to keep a draft local.
- **Research state** saves a checkpoint locally after import and native turns. Search for a term or enter a reference such as `M42`. Each provider has its own history. The index uses visible text, English and Chinese cues, and keyword retrieval. It can miss paraphrases or conflicting results. References show project-relative names, file sizes and SHA-256 digests for up to 12 cited files up to 8 MiB each. They establish file identity only. There is no automatic replay.
- **Review handoff** prepares text locally for the receiving agent. Open **Edit** to inspect the exact outgoing text. Review private facts, quoted instructions and filenames. Automated masking can miss sensitive material. File bodies are not automatically attached. The recipient may already have its own history. After approval the provider saves a native session, which Studio reuses on subsequent turns.
- **Quick question** uses a separate one-off model request with optional context. Use this for an on-device Apple model when available or to select text for a one-off question. **Choose messages** and importing arbitrary files create local copies without attaching a native agent. Logs are limited to 64 MiB each.
- **Research → Stop all local runners** also stops the active local turn. Use Dashboard → Disconnect to remove the saved login.

## Work across people

Choose **Delegate** to share an editable brief from the conversation. Use **Task inbox** to claim work, check progress or review results. These actions require a lab account. [Follow a full round trip](../docs/studio-delegation.md) or [connect GitHub Copilot through ACP](../docs/acp.md).

## Native conversation boundaries

Studio uses Codex App Server, Claude Code print mode and Copilot ACP. The installed CLIs must support the options in the bundled adapters. Conversation turns disable shell execution and external tools. Studio checks the original directory, while new provider conversations use a separate folder under `~/Library/Application Support/Research OS/Workspaces`. Use **Prepare experiment** to move selected Python into a separately approved local sandbox. Original provider logs and provider-side data live outside the encrypted Studio vault.

If Codex reports an active writer, cancel to keep the draft or approve **Continue in a branch**. The new thread has a distinct ID. For a Studio-created Codex branch, the local history reader validates its original session and fork boundary before combining earlier messages with newer turns. Moving or deleting the original project, removing session logs or revoking discovery can prevent retrieval. **Refresh** reloads available history. A missing provider session never silently becomes a new conversation.

## Storage and recovery

Studio stores the notebook, drafts and publication queue in one authenticated AES-256-GCM file at `~/Library/Application Support/Research OS/Studio/studio.vault`. A random key lives in the non-syncing login Keychain. The key is separate from the file. A rebuilt ad hoc app can prompt for Keychain authorization. Verify the build before granting access.

The vault uses a fresh nonce and atomic replacement, rejects competing writers and stops if authentication fails. The encrypted document supports up to 64 MiB of plaintext JSON. File size and change times remain visible. An unlocked Mac, malware with access to the user session, screenshots, backups and the original provider logs are outside this protection.

Keep a recoverable backup of the Mac and login Keychain. A vault file alone cannot restore a lost key. There is no cloud vault backup, key escrow, recovery phrase or automatic transfer to another Mac. Do not delete the Keychain entry or the vault to resolve a load error. Restore the matching pair or contact your lab administrator.

## Delegate from a reply

Choose **Delegate** and set a destination beside each task. **Local agent** runs on your Mac without lab sign-in. **Post to lab** creates an open call unless you expand the task and choose a member. **Remote agent** queues work for an opted-in lab runner. Uncheck **Shared context** to omit the checkpoint from every task. See [delegation](../docs/studio-delegation.md) and [managed sign-in](../docs/managed-auth.md).

For an approved local plan, **Autopilot** saves an encrypted checkpoint, retries an interrupted read-only task once and keeps independent branches moving when one answer needs review. The red window button hides an active plan. Click the Dock icon to reopen it. Sleep and Quit stop local processing. Wake or reopen before the original deadline to resume eligible tasks. **Pause Autopilot** revokes approval. See [the council and recovery guide](../docs/autopilot-council.md).

For ordinary local work, **Approve and run** covers the displayed tasks once, within the combined time budget. **Stop run** ends approval and keeps saved answers. Open **Local tasks → Run remaining tasks** to resume without repeating completed work. The agent can prepare answers and code drafts. Executing experiments requires a separate runner.

## Selective sync

Choose **Share result** on a note or reply. The title starts generic to avoid copying the private notebook title. Edit the proposed text and review it. Only a random publication ID, title and text are uploaded. An account check identifies the destination before sending. Only an expiring Studio session is saved in Keychain. Your personal code is used for sign-in only. The encrypted vault remembers the membership, so a different account cannot consume a pending queue. Use token rotation to renew the same membership.

**Save for later** queues the exact reviewed text locally. Open **Dashboard** to send, retry, cancel an unsent copy or withdraw a result. Nothing retries automatically. A lost acknowledgement leaves an unconfirmed copy. Retrying uses the same ID. Withdrawal clears the active server copy and retains an ID marker so a delayed retry cannot restore it. Downloads and backups can remain. A result belongs to your own dashboard and is accessible to server administrators. It is a snapshot. Editing or deleting the original does not alter that copy or pending transfers.

## Shared lab

Choose **Shared lab** (⌘2) for the existing connected workspace. It still requires a lab login and stores sessions and files on the server. No private notebooks are transferred when opening it. Existing cloud work remains available there. Use **Research → Local agents** to check tools. **New research** can launch an approved local runner. Prepare the [pinned Docker image](../docs/experiments.md) for isolated experiments. [Autonomous experiments](../docs/autonomy.md) require separate opt-in and a budget.

The initial chat grant lasts until logout, stopping all runners or quitting. Each experiment-enabled launch asks for separate native approval. A maximum of eight session runners may be active in this app. On session-key expiry, reconnect from **Agent on this Mac**. Use **Research → Stop all local runners** or quit to stop every app-managed runner. This does not uninstall any separate login companion.

## Continue existing research in Shared lab

In the Mac app, open **Research sessions → Continue existing research**. Approve local discovery once, or choose **Browse a file instead**. Use **Research → Forget history permission** to withdraw permission. The next time you open the picker it will ask again.

- The picker scans the default Codex sessions and Claude Code projects directories on demand. It shows local titles, project names when available, and last modification times. Search and filter by provider. Titles can fall back to the first recognized question or “Untitled conversation”.
- Choose a conversation to search its messages. Check individual turns or select the last six. Edit sensitive details and review local paths before continuing. The new title defaults to a generic provider label to avoid copying an excluded question. A selected file must be at most 64 MiB.
- **Continue to setup** passes your chosen text, source label, new title and optional next question to the lab page. Choose Codex or Claude Code, confirm your model and review before saving. Select **Plan delegation** to draft tasks on the next agent turn. Saving creates a separate lab session. No later changes sync automatically.
- **Copy resume command** copies a command for the original provider when the filename has a recognized session UUID. Run it yourself in Terminal in the original project folder. This path leaves the conversation in its provider and creates no lab session.

The picker uses a separate, nonpersistent WebKit window with a bundled parser and no network access. The lab page cannot request a directory listing or read a file by path. The already selected text enters a trusted remote page, so do not use confidential data on this pilot.

Build a separate test copy with `desktop/build.sh --recent-preview`. Run `".runs/Research OS Recent.app/Contents/MacOS/ResearchOS" --check-recent` for a synthetic two-provider WebKit test and `PYTHONPATH=. python3 checks/recent_bridge.py` for the local board integration test.

## Build and verify

Use macOS 13 or later with Python 3.11+ and the Xcode Command Line Tools. The build downloads and verifies pinned Monty runtime wheels. Run these commands from the repository root.

```sh
desktop/build.sh
".runs/Research OS.app/Contents/MacOS/ResearchOS" --smoke-test
open ".runs/Research OS.app"
```

By default the universal build uses this Mac’s pinned local signing identity if configured. It otherwise uses ad hoc signing. There is no Developer ID signing, notarization or background installation. When macOS blocks a downloaded build, use a locally built copy from a trusted checkout. A public release requires a distribution signing and notarization process.

Run `checks/vault.sh --keychain` for an isolated temporary Keychain and file test. Use `--check-continue` to test local continuation by session ID. Use `--check-offline` on the built executable to verify encrypted save, reload and pending publication retention. The smoke test loads the pilot's login page, verifies local discovery and rejects invalid bridge actions. It launches a bundled Python child with a synthetic invalid worker key and expects a denial. It makes no provider calls.

## Keep Keychain access across local upgrades

For a private Mac, run `desktop/local-sign.sh --setup` once. This creates a ten-year, self-signed, code-signing-only certificate in your login Keychain, with a non-exportable private key. It pins the public certificate fingerprint in `~/.config/research-os/local-signing.sha1`. It does not install a trusted root. Only sign code you trust on this account.

Quit Studio normally, then run `desktop/install-local.sh` from the reviewed checkout. Open `~/Applications/Research OS.app`. The installer builds from source, checks the signature and keeps the previous app for rollback. Keep using this command for updates. Downloaded preview ZIPs have a separate signing identity.

During migration, macOS can request **Always Allow** for **codesign** to use the local signing identity and for **ResearchOSKeychain** to read Studio’s existing notebook key. An existing lab login can need separate approval on its next use. A one-time **Allow** only grants access for that operation.

The login Keychain can track local builds by executable hash even when the certificate stays the same. Local builds reuse the exact signed helper under `~/Library/Application Support/Research OS/LocalSigning` while its sources and certificate are unchanged. Studio and the helper verify each other’s live code signatures. The helper only handles the two fixed Studio items. It has no network listener and exits after one request. Updating that helper, replacing the signing identity, changing Keychain permissions or losing the cached binary may require a new approval. Keep your original vault and Keychain backed up.

Run `checks/local-signing.sh` to verify that an ad hoc client cannot use the helper. This check never requests a notebook key. For distribution use the release packaging flow below, which excludes the private helper.

## Release packaging

Use `desktop/package.sh preview` for the explicitly labeled ad hoc lab preview. The shared gateway serves only `downloads/Research-OS-preview.zip` to authenticated lab leads and researchers. Keep the archive outside the static directory.

For a Developer ID release, install the signing identity and its private key in Keychain. Store the notary profile locally with `xcrun notarytool store-credentials ResearchOS`. Set `DEVELOPER_ID` to the full Developer ID Application identity and run `desktop/package.sh`. The script checks Apple acceptance, staples the ticket, and verifies the extracted app with Gatekeeper before writing `.runs/Research-OS-notarized.zip`. Publish that release separately and update the preview labels only after testing.

## Trust boundary

Only the top frame of the configured HTTPS pilot can call the shared lab bridge. The bridge allows discovery, session start, stop and stop-all. The origin and runner entry point are fixed. A temporary session credential goes into the child process through a pipe. No shell command, arbitrary file path, provider secret or reusable lab login is passed through the launch arguments.

The shared lab is remote code and must be trusted. Its operator can update the web UI. While authorized, the pilot can dispatch provider requests to local sessions. Keep the dashboard secure and review provider billing and session content. The default app does not start experiments unless explicitly approved. A fresh build is required to update the bundled runner.

## Run an autonomous experiment

Choose **Experiments → Autonomous experiment**, or open a saved result and choose **Follow-up experiment**. Prior output files start unchecked. Select only what the provider should see. Give a concrete question and a measurement. For example, ask for the difference between two treatment means, the number of observations, and any missing values.

1. Choose Codex or Claude Code and the local runtime. Monty handles lightweight calculations. Docker offers the Python standard library. Scientific Python uses your local locked Docker image. Apple GPU runs fixed Metal operations on numeric inputs. No experiment can install packages. Each attempt starts a fresh, tool-restricted provider session.
2. Set one to three attempts and a total time limit. The optional numeric check should be a known input invariant, such as an expected sample count. The required artifact is a nonempty JSON object in `output/result.json`.
3. Approve once. The objective, selected input contents and bounded feedback from unsuccessful attempts may go to the chosen provider. Account usage and provider logging apply. Unselected notebook messages stay out of the request. The generated code runs offline in the selected sandbox for at most 20 seconds per run.
4. Studio retries malformed outputs and execution errors within the approved limits. It retains valid measurements that miss a threshold. A fresh replay checks the selected script. Inspect the attempt history, script, output and hashes before accepting a claim. Keep Studio open during execution. Stopping or timing out may leave no completed record.
5. Use **Add to notebook** to link a completed experiment. The local encrypted record includes the attempt history. File exports are unencrypted.

## Scientific Python and Apple GPU

In **Experiments → Autonomous experiment**, choose **Scientific Python** or **Apple GPU · Metal** under **Local runtime**. For a saved result, choose **Follow-up experiment**, change the agent or runtime and select the artifacts to share. Selecting the same filename as a previous output is fine. Inputs and outputs live in different directories.

### Scientific Python

Start local Docker and pull the base image listed below. From the repository root run this command to prepare NumPy, pandas, SciPy and the optional mpmath example.

```sh
python3 scripts/setup_science.py --extra scripts/science-extra.example.json
```

Without `--extra`, setup installs only the base scientific package set. To add your own packages, provide a JSON object mapping normalized distribution names to exact versions and SHA-256 hashes of reviewed Linux CPython 3.12 wheels for the local Docker architecture. Include transitive dependencies. The example file shows the format. No source builds or arbitrary package URLs are accepted. Setup downloads the wheels from PyPI, verifies hashes and installs them in a network-disabled container. Inspect package provenance before approving a lock. Hashes identify bytes and cannot establish that a package is trustworthy.

Setup replaces the active profile on this Mac. Jobs run with one CPU, 1 GiB RAM and no network or host mounts. The profile records the Docker image ID, wheels and versions. Exact replay rejects an image change. A new verification plan can compare a different environment. During autonomous planning the selected provider receives package names and versions along with the selected inputs.

### Apple GPU · Metal

Choose the Metal program type for a local operation or let an agent propose it. This example multiplies two flat, row-major matrices with dimensions 2×2 and 2×1.

```json
{"operation":"matmul","shape":[2,2,1],"a":[1,1,1,-1],"b":[10,7]}
```

The result array is `[17,3]`. Use `add`, `subtract` or `multiply` for equally sized vectors without a shape. Each number can also be a reference such as `{"file":"measurements.json","path":["rows",0,1]}` into an attached JSON input. The GPU helper accepts only these operations. It cannot load user shaders or Python. A compatible Apple Metal device is required. There is no CPU fallback.

Studio uses Float32, caps each matrix dimension at 512, and accepts up to 1,500 output numbers within the 32,000-byte artifact budget. The JSON receipt records the device, operation, precision and GPU timing. Timing varies across replays. Compare the numeric outputs and verify precision is suitable for the research. Frameworks such as CUDA or PyTorch and general GPU training jobs are outside this runtime.

## Request a live review on another machine

Choose **Request review → Send to lab member**. Connect to the private lab if prompted, select the recipient, and inspect what will be sent before posting. The final script, input files, logs, output, receipt, experiment name and review brief go to the lab server. Autonomous runs use a generic shared title to keep the original question private. Review generated code and outputs for details derived from the question. Prior agent attempts and unrelated notebook history stay local. Large packages over 64,000 characters require a file handoff.

On a second linked Studio installation, open **Task inbox**, claim the task and choose **Verify locally**. Inspect the code and approve a fresh run and replay. A reviewer can check the evidence manually or choose **Review with Claude Code** or another compatible agent. Check the provider input before sending it. Reviewers submit findings and evidence explicitly. The sender can request changes or accept the result. Acceptance does not automatically send the review to an agent.

The linked inbox polls every ten seconds while open. Linked notebook tasks refresh every thirty seconds while the notebook is visible. This is asynchronous collaboration. The recipient controls their own machine, credentials and resource approvals. No always-on agent or remote shell is required.

## Run a local experiment

Choose **Prepare experiment** under a note, agent reply or local task result containing a fenced Python block. Select the block, review it, and optionally add UTF-8 data files. **Experiments** also accepts a new script or an imported JSON package. Nothing runs on import.

### Plan, run and verify

1. Choose **Plan & verify** from the editor or a saved result. Studio inspects Python imports and likely artifact paths, then shows input review, execution, replay, evidence checks and synthesis. This plan starts with executable code. Use **Delegate** for breaking down an open-ended question.
2. Review the files and runtime. Monty 1.7.0 is bundled for lightweight scripts with a 64 MB heap. The adapter still requires local Python 3.11+. Docker handles other standard-library workloads. Import detection is a hint and can miss dynamic dependencies. Neither runner installs arbitrary packages or silently changes runtimes.
3. Select **Run & verify**. One approval covers two runs with a total deadline of twice the script limit plus ten seconds. New drafts with a likely missing math, statistics, csv, json or hashlib import may offer up to three attempts. Only the displayed import may be added after a matching NameError. Saved handoffs with a prior receipt run unchanged. Use **Stop workflow** to interrupt.
4. Inspect **Research synthesis** and expand the workflow to review both receipts. Generic checks cover input and output integrity, logs, exit status and replay. The Bank development scorer also has a second implementation that checks the paired rows and totals from the ledger. Neither check certifies the underlying experiment. **Add to notebook** preserves the summary and links to the evidence.
5. Choose **Request review** to export a local, unencrypted handoff. Inspect the included data, then share through a channel appropriate for your lab. The recipient uses **Experiments → Import JSON → Plan & verify**. Treat the brief and code as untrusted. Returned receipts are compared against local runs. Identical output from another runtime is labeled separately. The file does not authenticate its author. To return results use **Export run** or **Request review** with a follow-up brief.

### Docker setup for single runs

Python scripts requiring the Docker runtime need the pinned base image. Start local Docker and prepare the pinned Python image once.

```sh
docker pull python@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
```

Choose **Run in sandbox** and approve the local run. Python has the standard library, 1 CPU, 256 MiB, 32 processes and 1–60 seconds. No network, mounted host folders or host Python fallback. Write small UTF-8 results into the existing `output/` directory. **Stop run** interrupts active execution.

Example import package with one input file

```json
{
  "name": "Count measurements",
  "entrypoint": "experiment.py",
  "timeout": 10,
  "files": [
    {"name": "experiment.py", "content": "from pathlib import Path\nPath('output/count.txt').write_text(str(len(Path('data.txt').read_text().splitlines())))"},
    {"name": "data.txt", "content": "3\n5\n"}
  ]
}
```

Use flat filenames and at most 20 files including the script, 64,000 characters per file and 128,000 combined. A run saves code, inputs, logs, runtime identity and captured results in the encrypted local notebook. **Add to notebook** inserts a reference and artifact hashes. **Replay exact run** checks the saved image, exit status, logs and artifacts. A failed script can fail identically. Review the operation and data independently before accepting a finding.

**Export run** saves an unencrypted JSON file including input contents. Reimporting loads the code and inputs for review. Large data pipelines, arbitrary GPU programs and model training still require a separate runner. A scoring package can check that runner's evidence in Studio without regenerating it.
