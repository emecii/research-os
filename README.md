# Research OS

**A local-first workspace for research that moves between people and AI agents.**

Start with a question in Codex or Claude Code. Hand a collaborator the evidence they need, track what they tried, and bring the reviewed result back into the original conversation.

[![Tests](https://github.com/emecii/research-os/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/emecii/research-os/actions/workflows/test.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-196455)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-196455)](#run-the-local-example)
[![Research Studio for Mac preview](https://img.shields.io/badge/macOS-13%2B%20preview-196455)](#use-research-studio-on-mac)

[Try locally](#run-the-local-example) · [Read a sample report](examples/latency-report.txt) · [Mac setup](#use-research-studio-on-mac) · [Field guide](docs/field-guide.md) · [Contribute](CONTRIBUTING.md)

> **Pilot status** — The local example runs without an account. The hosted lab is invite-only. Use synthetic or public data while evaluating the project.

![Research OS showing a completed latency study, three analysis steps and an independent arithmetic check](docs/quickstart.png)

## Run the local example

**Does a change actually reduce latency, or does one slow request change the answer?** Run the comparison on your own machine with Git and Python 3.11+ on macOS or Linux. The example uses the standard library and two local CPU workers. It needs no model, API key or Docker installation.

```sh
git clone https://github.com/emecii/research-os.git
cd research-os
python3 studio.py --db demo.db
```

1. Open [Objectives](http://127.0.0.1:8765/?view=objectives) and choose **Try a sample objective**. On a board with existing work, choose **New objective → Load CPU example**.
2. Select **Post objective**. The analyst profiles the samples, compares their means and checks sensitivity to outliers. A separate process recomputes the arithmetic.
3. Open **Verification evidence** and select **Download report**. Compare it with the [sample output](examples/latency-report.txt).

The candidate averages **1.125 units slower**. Remove the slowest observation in each group and it averages **3.714 units faster**. The verifier supports the calculation. Whether excluding those observations makes sense is a research decision.

Press **Ctrl+C** to stop the board and workers. The results stay in `demo.db`. Restart with the same command to reopen them. Keep this unauthenticated board on a trusted machine.

## Take a question through review

| I want to… | Start here |
| --- | --- |
| Continue a session in another agent | [Import a session](desktop/README.md), review the proposed handoff and choose what the receiving provider sees. |
| Split work across a team | [Delegate from a conversation](docs/studio-delegation.md). Run independent tasks in parallel and track dependencies. |
| Challenge a result automatically | [Run calibration](docs/research-direction.md#run-calibration). Codex analyzes evidence and Claude Code reviews it under one deadline. |
| Ask a professor to steer | [Create a review link](docs/guest-review.md) for one approved snapshot. Guests can comment without installing Studio. |
| Review work completed with or without AI | [Post a lab problem](docs/problems.md) with explicit criteria and separate evaluation from acceptance. |

## Use Research Studio on Mac

The Mac app keeps an encrypted local notebook. Notes work offline. Running a provider requires its CLI, sign-in and usually internet access. Provider usage and logging apply.

**For the current features**, build from the repository root on macOS 13+ with Python 3.11+ and Xcode Command Line Tools. The build fetches pinned runtime dependencies.

```sh
desktop/build.sh
open ".runs/Research OS.app"
```

Choose **New research** or **Import session**. To try a supervised review, open **Project → Set North Star**, save the original question and plan, then add evidence and choose **Run calibration**. Review the disclosure and time limit before approving. The loop performs read-only analysis and drafts a brief locally. [Experiment execution](docs/autonomy.md) and publishing require separate approval.

The [older Mac preview 0.15.2](https://github.com/emecii/research-os/releases/tag/mac-pilot-0.15.2) predates calibration. It lacks Apple notarization. If macOS blocks it, keep your security settings and follow the [source build guide](desktop/README.md#build-and-verify).

## Data and access

- **On your Mac** — Back up the notebook and login Keychain. Losing the encryption key can make the notebook unrecoverable. The browser example uses a separate SQLite file.
- **With an agent** — Check the outgoing context, including any sensitive details in summaries. A resumed provider session can already contain earlier messages.
- **In a shared lab** — Shared sessions and uploaded files live on the lab server. Anyone with a guest link can read its snapshot and comments until expiry or revocation. Share links privately.

[Set up a lab](docs/deployment.md) · [Manage access](docs/access.md) · [Connect workers](docs/worker.md) · [Research Bench](bench/README.md) · [Report a vulnerability privately](SECURITY.md)

## Help improve Research OS

Try the example and tell us where you lost track of the evidence or needed an extra click. [Open an issue](https://github.com/emecii/research-os/issues/new/choose) with a synthetic example, or follow the [contribution guide](CONTRIBUTING.md) to run tests and propose a change.

## License

Research OS is licensed under the [Apache License, Version 2.0](LICENSE). Third-party components and datasets retain their respective licenses. See the [client notices](docs/client-licenses.txt) and [venue data notices](desktop/offline/venues-license.txt).
