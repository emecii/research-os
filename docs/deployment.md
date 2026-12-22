# Single-host lab deployment

Use one host with encrypted local storage, an internal HTTPS name and a trusted administrator. This build targets a small lab using non-sensitive data. The API serializes writes in SQLite and returns the complete project queue. Evaluate queue size, retention, host security and data policy before expanding access. Do not run replicas over a network drive.

## Start the gateway

Set the origin to your own HTTPS name, without a trailing slash. Only the reverse proxy should reach the loopback port.

```sh
export RESEARCH_OS_ORIGIN=https://lab.example.edu
docker compose up --build --wait
curl -f http://127.0.0.1:8766/healthz
docker compose exec board python lab_access.py --db /data/lab.db issue --project pilot --name "Lab lead" --role lead
```

Configure the institution's TLS proxy to forward that exact Host to http://127.0.0.1:8766. Preserve Origin and Authorization. Reject other hostnames, disable caching, limit bodies to 512 KiB, throttle authentication attempts and CPU-intensive POSTs, and exclude credentials and request bodies from logs. Restrict access to the lab network. An example Nginx fragment inside a TLS virtual host follows. Define the zones at http scope first.

```nginx
# http scope
limit_req_zone $binary_remote_addr zone=lab:10m rate=10r/s;
limit_req_zone $binary_remote_addr zone=cpu:10m rate=6r/m;

# inside the TLS server block
client_max_body_size 512k;
proxy_set_header Host $http_host;
location = /api/compare {
    limit_req zone=cpu burst=3 nodelay;
    proxy_pass http://127.0.0.1:8766;
}
location / {
    limit_req zone=lab burst=20 nodelay;
    proxy_pass http://127.0.0.1:8766;
}
```

The ASGI service always requires shared-mode credentials. The local demo database cannot be reused in shared mode. For a direct installation use Python 3.13, install requirements-server.txt with --require-hashes, set RESEARCH_OS_DB to a private absolute path and run `python -m uvicorn gateway:create_app --factory --host 127.0.0.1 --port 8766 --no-proxy-headers --no-access-log --limit-concurrency 40`. Keep development server.py private.

## Before onboarding

1. Check that a clean browser sees sign-in and unauthenticated API requests return 401. Run the CPU example with a lead token.
2. Issue distinct researcher and worker credentials. Verify a second project cannot see the task. Revoke a worker during a synthetic run and confirm its task reopens. See [access control](access.md).
3. Set storage alerts, monitor /healthz, and test backup restoration. The health check confirms database readability. It does not establish capacity or worker availability.
4. Browser credentials use tab session storage. Close the tab or sign out on shared devices. Keep worker secrets in an approved secret manager.

## Backup and recovery

Use SQLite's online backup API. Store the resulting snapshot encrypted with restricted access. The snapshot contains plaintext project data and credential digests. For example, with a new backup filename on a trusted host:

```sh
umask 077
docker compose exec -T board python -c 'import sqlite3; sqlite3.connect("/data/lab.db").backup(sqlite3.connect("/tmp/snapshot.db"))'
docker compose cp board:/tmp/snapshot.db ./lab-snapshot.db
docker compose exec -T board rm /tmp/snapshot.db
```

For recovery, stop incoming traffic and workers. Restore into a fresh private volume, leaving the original intact. Run PRAGMA integrity_check and require an ok result. Revoke **all** restored credentials with lab_access.py before opening traffic so a backup cannot revive an old token. Issue replacements, compare known task counts and attachment hashes, and repeat the onboarding checks. Keep the previous working image and its matching database snapshot together for rollback.

## Evidence archive

The Evidence tab stores up to 50 nonempty files per task, each at most 350 KiB. Uploads are append-only and deduplicated by name and SHA-256 within the task. Closing a task freezes its files. Treat downloaded data as untrusted. The application does not scan files or encrypt SQLite itself.

Use `python3 archive_task.py 2 --output .runs/review-2.zip` after creating .runs. The archive contains the full task, comments, decision history, external links, file metadata and verified attachment bytes. External links are references. Create-only output prevents accidental overwrite.

To publish, select an approved private repository with the same audience and add `--publish-private owner/repo` to an export with a fresh output name. This explicitly writes a content-addressed ZIP to the default branch using the local GitHub CLI. It can trigger repository workflows. Check governance and retention first. A failed transfer leaves the local archive intact. A retry with the same snapshot verifies any existing remote blob. This is an operator-controlled export, not continuous synchronization.
