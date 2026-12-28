# Contributing to Research OS

A useful first contribution is a reproducible account of where a researcher got stuck. [Run the example](README.md#run-the-local-example) and try to explain why the result changed. If the interface hides the answer, [open an issue](https://github.com/emecii/research-os/issues/new/choose).

**Use synthetic data in public.** Remove notebook contents, provider transcripts, machine paths, access tokens, guest links and identifiers from screenshots, logs and fixtures. [Report security concerns privately](SECURITY.md).

## Choose a change

Search [existing issues](https://github.com/emecii/research-os/issues) first. For a larger change, describe one user, the decision they need to make and how you would know the change helped. Discuss new dependencies, data sharing, migrations and changes to agent permissions before implementation.

| Area | Start reading | Focused check |
| --- | --- | --- |
| Notebook, review scores and branches | [Research direction](docs/research-direction.md), `desktop/offline/` | `node checks/steering_test.js` |
| Local workers and objectives | [Worker contract](docs/worker.md), `studio.py`, `node.py` | [Local example](README.md#run-the-local-example) |
| Dashboard copies and guest links | [Guest review](docs/guest-review.md), `publication.py` | `python3 -m unittest tests.test_guest_review tests.test_publication` |
| Mac integration | [Build and verify](desktop/README.md#build-and-verify), `desktop/Studio.swift` | Build locally and test the changed path with a disposable notebook. |

## Set up a checkout

Use Python 3.11+ and Git. For a pull request, fork the repository and substitute your fork URL below.

```sh
git clone https://github.com/emecii/research-os.git
cd research-os
git switch -c fix/describe-the-change
python3 -m venv .venv
source .venv/bin/activate
python -m unittest discover -s tests
```

These tests run without provider credentials. Optional integrations can skip when dependencies are missing. To match the expanded CI run, use the same virtual environment.

```sh
python -m pip install -r requirements-mcp.txt -r requirements-server.in httpx
python -m unittest discover -s tests
PYTHONPATH=. python checks/launch_readiness.py
```

For review and calibration UI changes, use a current Node.js release and Google Chrome. The browser checks below use synthetic sessions and simulated provider responses.

```sh
python -m pip install playwright
node checks/steering_test.js
PYTHONPATH=. python checks/direction_ui.py
PYTHONPATH=. python checks/timed_ui.py
```

The [CI workflow](.github/workflows/test.yml) lists the broader test matrix. Live provider tests can spend account quota. Run them only with explicit permission and approved inputs. Label simulated and live results separately.

## Preserve the research workflow

- Keep the original question, dissenting results and reviewer decisions recoverable. Test interrupted runs and reopening a project when changing persistence.
- Keep private context out of handoffs by default. Test both what arrives and what must stay local. Treat external feedback as untrusted data.
- For benchmark changes, include the baseline, units, budget, stopping rule and a reproducible command. Separate an arithmetic check from replication or acceptance.
- Follow the [design guide](docs/design.md) and [repository instructions](AGENTS.md). Prefer a regression test that fails before your fix. If an agent helps, inspect its changes and verify its claims yourself.

## Open a pull request

Keep one user-visible change per PR. Run `git diff --check`, inspect staged files, and push your branch to your fork. Open the PR against `main`. Describe how to reproduce the previous behavior, what changed and which tests you ran. Include a redacted before-and-after view for UI changes. Document any new permissions, migration or rollback steps.

## Contribution license

Submit only material you have the right to contribute. Under Section 5 of the [Apache License, Version 2.0](LICENSE), contributions intentionally submitted for inclusion in Research OS are covered by that license unless you explicitly state otherwise. If different terms apply, flag them before submitting. Preserve existing third-party licenses and attribution notices.
