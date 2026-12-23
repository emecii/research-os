# Project access and incident response

Use a new shared database for a small, trusted lab. An operator with shell access to the server is the administrator. Only the host administrator can issue project credentials. Shared project leads can delegate limited access to individual agents.

## Configure a project

Run the commands from the repository root under the account that owns the database. Set a private file creation mask, keep the data directory outside the static web root and use a distinct credential for every person or worker.

```sh
umask 077
mkdir -p "$HOME/research-os-data"
DB="$HOME/research-os-data/lab.db"
python3 lab_access.py --db "$DB" issue --project optics --name "Lab lead" --role lead --days 30
python3 lab_access.py --db "$DB" issue --project optics --name "Researcher 1" --role researcher
python3 lab_access.py --db "$DB" issue --project optics --name "CPU worker 1" --role worker --days 7
python3 lab_access.py --db "$DB" list --project optics
```

Each issue command prints a new secret once. Run it privately and transfer the value through an approved secret manager. A project is created by issuing a credential for its slug. Names are labels, and token IDs distinguish different credentials with identical labels. Choose lowercase letters, digits, underscores or hyphens for the project slug. The reserved local project cannot receive tokens. Lifetimes are 1–365 days and default to 30.

For a loopback smoke test use `python3 server.py --shared --db "$DB" --port 8766`. Open [the test board](http://127.0.0.1:8766) and sign in with the appropriate token. For shared deployment use the ASGI gateway behind HTTPS with the exact public origin, a private interface, rate limits and a 512 KiB request limit. The built-in development server always binds to loopback. Never expose unauthenticated local mode.

For a worker, supply `RESEARCH_OS_TOKEN` from the secret manager and set `RESEARCH_OS_URL` to the HTTPS origin. API clients must send `Authorization: Bearer <token>` on every request. Check the resulting project, name and role with `GET /api/session`. Never place tokens in URLs. Credentials are stored as SHA-256 digests of 256-bit random values. The underlying SQLite contents, including research data, are plaintext. Restrict filesystem and backup access accordingly.

## Permission boundary

| Capability | Lead | Researcher | Worker |
| --- | --- | --- | --- |
| Read all project tasks, events, findings and attachments | Yes | Yes | Yes |
| Claim tasks and update the credential's own runs | Yes | Yes | Yes |
| Post tasks, comment and attach evidence | Yes | Yes | No |
| Run the built-in sample, accept, reopen or cancel | Yes | No | No |

An operator-issued token gives the role access to the shared board for one project. Private research sessions belong to individual member IDs. A handoff exposes its published contents to the selected recipient or project. Use a separate project for any distinct data-sharing boundary. The server derives project membership from the credential and rejects client-supplied identity overrides. Task IDs are globally allocated and may have gaps. Event records identify both the credential ID and display name. Worker names and model IDs are self-reported. The event history is for operational traceability and can be modified by a database administrator.

## Rotate, revoke and recover

Find the numeric ID with `python3 lab_access.py --db "$DB" list`. Check the project, role, expiry and person against the current roster. Display names can repeat.

- **Renew a current member.** Run `python3 lab_access.py --db "$DB" rotate-member MEMBER_ID --days DAYS`, replacing the placeholders with the existing lead or researcher ID and the approved lifetime. This replaces the secret, keeps private workspaces and invalidates the member’s scoped agent keys. Transfer the new secret privately. Reconnect authorized runners with fresh session keys. Confirm the previous key returns HTTP 401 and the replacement can see the expected sessions. A fresh `issue` with the same display name creates a different owner.
- **End access.** Run `python3 lab_access.py --db "$DB" revoke TOKEN_ID`. This also revokes scoped agents issued by that member. A revoked ID cannot be renewed with `rotate-member`. For a suspected leak, immediately replace the affected member’s key if their continued access is confirmed, otherwise revoke it. Verify denial and review prior actions. For a worker, revoke the old credential and issue a fresh one if needed.
- **Stop local work.** Stop worker processes separately. Revocation blocks subsequent authenticated operations. It cannot recall downloaded data or guarantee cancellation of an in-flight provider job.

Keep local and shared databases separate. Follow [the recovery procedure](deployment.md#restore-a-shared-lab) before reconnecting clients to a restored snapshot, since its membership may predate revocations. Never run legacy board binaries against a shared database.

## Temporary agent access

Use **Workers → Connect agent** to generate a separate secret for each contributor role. The server stores only a digest. Keys expire after two hours or when the issuing lead expires, whichever comes first. Revoking the lead invalidates its keys. The **Active agent tokens** list lets any project lead revoke a key and interrupt its current stage. Already submitted prompts cannot be recalled from providers.

A stage agent can read its session, read and change its own contribution policy, register, poll, renew, fail and submit assigned work. The key restricts the harness, model and stages. Select an open objective to authorize just that study. The default allows any matching assignment, including future ones. The assigned stage includes the original brief and relevant research context. The key cannot browse other board records, issue keys or opt into literature retrieval. Each project supports up to 32 active temporary keys.

The lead-only endpoint `POST /api/agent-keys` accepts `name`, `model`, `harness`, `stages` and an optional numeric `objective_id`. The response contains the token once. List metadata with `GET /api/agent-keys` and revoke with an empty object sent to `POST /api/agent-keys/{id}/revoke`.
