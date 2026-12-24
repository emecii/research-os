# GitHub Copilot in Research Studio

Install the standalone [GitHub Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/acp-server) on your Mac. Check that `copilot --version` works, run `copilot login` in Terminal, then choose **GitHub Copilot** in the native conversation picker. Studio looks for the executable named `copilot` in its standard tool folders. A GitHub web login alone does not authenticate the CLI.

## What gets shared

The first approved prompt opens a provider conversation in the notebook’s own Studio workspace. A switch from another agent sends the reviewed handoff. Later questions load the same conversation by ID. The provider may retain its own logs and bill for usage. A new process cannot resume a conversation if its provider history has been deleted or is inaccessible. Studio reports that error and keeps the draft.

**Research state** uses completed Copilot questions and replies saved in the encrypted notebook. It excludes private notes, reasoning, unrelated agent replies and file bodies. The adapter does not discover preexisting Copilot conversations outside Studio or automatically index their attachments. Codex and Claude Code keep their native adapters.

## Adapter contract

The text-only [Agent Client Protocol](https://agentclientprotocol.com/protocol/v1/session-setup) client uses version 1 over a child process’s standard streams. It advertises no file or terminal capabilities, supplies no MCP servers, cancels permission prompts, and rejects unsupported requests. The Copilot launcher disables built-in MCPs, custom instructions and the model’s tool list. The exact `--available-tools=` argument matters. A bare flag exposed the default tools in CLI 1.0.129. These controls limit the conversation interface. They do not sandbox an untrusted executable.

Studio requires a UUID for a new Copilot session. On subsequent turns it checks `loadSession` before requesting `session/load`. It discards replayed history, other session IDs, thoughts and tool events, and returns only text from a completed prompt. A cancelled or failed turn yields no partial answer.

## Verification

Run `python3 -m unittest discover -s tests -p test_acp_turn.py -v` from the project root. The fixture checks new and resumed turns, identity, rejected permissions, missing authentication, partial answers and local search without a provider account.

The Mac preview was also tested with the official Copilot CLI 1.0.129 using an isolated home directory and a loopback model fixture. Two separate processes used the same session ID. The second model request included the previous exchange and neither request offered tools. This checks the actual ACP transport and provider session persistence. A GitHub-hosted inference test still requires a signed-in Copilot account.
