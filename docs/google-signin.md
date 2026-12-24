# Google sign-in for the private results dashboard

Google sign-in gives a pre-approved lab member a one-hour read-only browser session. They can view the dashboard projection for their existing membership, including their own accepted summaries and saved reports. The session cannot open private chat history, post tasks, approve work, create runner credentials or launch an agent. Studio and the Problems board support [managed email sign-in](managed-auth.md) or a personal lab credential. This setting concerns access to existing server data. It does not relocate any stored research.

## Set up the host

1. Serve the dashboard on a DNS hostname with a trusted HTTPS certificate. The current IP-only pilot cannot register its callback under [Google’s redirect URI rules](https://developers.google.com/identity/protocols/oauth2/web-server#uri-validation). The Google button stays hidden there. Use an existing institutional subdomain if available.
2. In Google Cloud, configure OAuth branding and audience. For a testing app, add the intended test users. Create a **Web application** OAuth client. Set the authorized redirect URI to the exact site root with the trailing slash, such as `https://research.example.edu/`. Only the `openid email` scopes are requested. No Google Drive access or offline permission is needed.
3. Set the server environment using your deployment secret manager. Set `RESEARCH_OS_ORIGIN` to the same HTTPS origin **without** the trailing slash, `RESEARCH_OS_GOOGLE_CLIENT_ID` to the web client ID and `RESEARCH_OS_GOOGLE_CLIENT_SECRET` to its secret. Use the default HTTPS port. Keep the secret out of browser code, Git, build arguments and logs. Docker Compose forwards these variables to the board service. For a direct deployment, install the pinned server dependencies with `python -m pip install --require-hashes -r requirements-server.txt`, then restart the gateway.
4. Configure the proxy to drop query strings from access logs, disable request and response body logging, and rate-limit the login endpoints. The callback URL briefly carries a single-use code. The gateway needs outbound HTTPS to Google's token and signing certificate endpoints.
5. Verify `GET /api/auth/google` responds with `{"enabled":true}`. This indicates that the server has a plausible hostname and client configuration. A successful login with an enrolled test account is the final configuration check.

## Enroll a member

Run the following on the protected host, replacing the database path, project, member ID and example email. In Compose, prefix each command with `docker compose exec board`.

```sh
python lab_access.py --db /data/lab.db list --project pilot
python google_identity.py --db /data/lab.db --member 7 --email professor@example.edu
```

Confirm the address and ID with the account owner before enrollment. Only active leads and researchers qualify. Each address maps to one member. Google must verify a Gmail address or attest to a managed Workspace account. On first sign-in the server binds the account's stable Google subject ID. Reusing the same email with another Google account does not transfer membership. For a change of account, explicitly unlink and repeat enrollment.

```sh
python google_identity.py --db /data/lab.db --member 7 --unlink
```

Unlinking ends all Google sessions for this member. Rotating their lab credential ends existing web sessions while preserving enrollment. Revoking or expiring the membership blocks access. Google sign-out ends only the current Research OS browser session. To suspend Google sign-in across the site, remove the client settings and restart the service. Before restoring a backup, reconcile enrollment and delete stale challenges and web sessions from the restored database.

## Verification

The browser uses authorization code flow with PKCE. Pending challenges expire after ten minutes and can be consumed once. The server uses Google's authentication library to verify ID tokens and checks nonce, verified email, and enrollment locally. The board stores the enrolled email and Google subject, plus digests of login challenges and session secrets. It does not save Google ID, access or refresh tokens. Protect the database and its backups.

Run `python -m unittest discover -s tests -p test_google_identity.py -v` with the server dependencies and HTTPX installed. Tests exercise a simulated callback, offline signed credentials and scope boundaries. For a live smoke test, log in with an enrolled member, verify the expected reports, sign out and confirm the dashboard requires sign-in. Check that an unenrolled account is refused.
