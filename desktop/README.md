# Research OS for Mac

This pilot is a macOS 13+ AppKit application. It opens the existing lab dashboard in WebKit and starts approved Codex or Claude Code sessions locally. It needs a network connection and a pilot login. It does not store a copy of the lab database on this computer.

## Try it

1. Install Python 3.11 or newer and sign in to Codex or Claude Code. The app looks in your home folder's .local/bin, Homebrew, /usr/local/bin, Docker Desktop's CLI directory and standard system locations. It checks whether a CLI is installed. Sign-in and model access are verified when the CLI runs.
2. Open **Research OS** and sign in with your lab access code. Under **Research → Local agents**, check what the app detected.
3. Select **New research**, choose a provider and model, and leave **Start on this Mac** enabled. Accept the native permission prompt. You can also open an existing session and choose **Agent on this Mac**.
4. For Python experiments, prepare the [pinned Docker image](../docs/experiments.md). Enable experiments for the session. [Autonomous experiments](../docs/autonomy.md) also require a separate opt-in and a budget on the board.

The initial chat grant lasts until logout, stopping all runners or quitting. Each experiment-enabled launch asks for separate native approval. A maximum of eight session runners may be active in this app. On session-key expiry, reconnect from **Agent on this Mac**. Use **Research → Stop all local runners** or quit to stop every app-managed runner. This does not uninstall any separate login companion.

## Build and verify

Install the Xcode Command Line Tools and run these commands from the repository root.

```sh
desktop/build.sh
".runs/Research OS.app/Contents/MacOS/ResearchOS" --smoke-test
open ".runs/Research OS.app"
```

The build creates an ad hoc signed binary for Intel and Apple silicon. There is no Developer ID signing, notarization or background installation. When macOS blocks a downloaded build, use a locally built copy from a trusted checkout. A public release requires a distribution signing and notarization process.

The smoke test loads the pilot's login page, verifies local discovery and rejects invalid bridge actions. It launches a bundled Python child with a synthetic invalid worker key and expects a denial. It makes no provider calls.

## Release packaging

Use `desktop/package.sh preview` for the explicitly labeled ad hoc lab preview. The shared gateway serves only `downloads/Research-OS-preview.zip` to authenticated lab leads and researchers. Keep the archive outside the static directory.

For a Developer ID release, install the signing identity and its private key in Keychain. Store the notary profile locally with `xcrun notarytool store-credentials ResearchOS`. Set `DEVELOPER_ID` to the full Developer ID Application identity and run `desktop/package.sh`. The script checks Apple acceptance, staples the ticket, and verifies the extracted app with Gatekeeper before writing `.runs/Research-OS-notarized.zip`. Publish that release separately and update the preview labels only after testing.

## Trust boundary

Only the top frame of the configured HTTPS pilot can call the bridge. The bridge allows discovery, session start, stop and stop-all. The origin and runner entry point are fixed. A temporary session credential goes into the child process through a pipe. No shell command, arbitrary file path, provider secret or reusable lab login is passed through the launch arguments.

The dashboard is remote code and must be trusted. Its operator can update the web UI. While authorized, the pilot can dispatch provider requests to local sessions. Keep the dashboard secure and review provider billing and session content. The default app does not start experiments unless explicitly approved. A fresh build is required to update the bundled runner.
