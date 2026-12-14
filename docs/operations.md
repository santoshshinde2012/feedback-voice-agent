# Operating Feedback Voice Agent

This guide covers one trusted operator, one server process, and one persistent SQLite database. The [quickstart](../README.md#run-your-first-call) runs entirely with scripted data. Use the [live setup guide](live-setup.md) before taking microphone calls.

## Deployment boundary

- Run the native server on loopback. The API checks the TCP peer, HTTP Host, and browser Origin for calls, streams, reports, and exports. The health, readiness, configuration, and OpenAPI endpoints are public to anyone who can reach the listener.
- Keep the browser and API on the same origin. If a separate local development client needs access, add its exact origin, including the port, to `FEEDBACK_AGENT_CORS_ORIGINS`. Only individual HTTP or HTTPS loopback origins are supported. An allowed client can read reports and start metered calls.
- Run one process. Session reservations, negotiated peers, event history, and rate limits live in memory. Only completed reports survive restarts. A second worker cannot resume a call or replay events from the first.
- Keep the service off public networks. A shared deployment needs an identity and authorization model, session ownership checks, network controls for signaling and media, and shared or explicitly routed session state. The local API has no login, account separation, or user-specific permissions.
- Use a dedicated OS account and a private directory for `SQLITE_PATH`. Restrict access to existing databases, logs, exports, and backups. The native launcher creates new files with a restrictive umask. It leaves existing file modes unchanged.

## Build and launch

Use Python 3.12 and Node.js 22.14 or later in the 22 series. From the repository root, run the following before deploying a revision.

```bash
make setup PYTHON=python3.12
make check
make app
```

`make setup` installs Python packages using [constraints.txt](../constraints.txt) and uses `npm ci` with the [web lockfile](../web/package-lock.json). The server serves `web/dist`. Rebuild after frontend changes. Restart after backend or configuration changes. Run the process from the repository root so it finds the YAML defaults and static bundle.

For Docker, use Compose with support for optional environment files. Start with a private project network and keep the default loopback port mapping.

```bash
docker compose up --build --wait
docker compose ps
```

Set `PORT=7866` before the Compose command to use another host port. The container listens on port 7865. It runs as a non-root user with a read-only root filesystem and stores reports in the `feedback-data` named volume at `/app/data/feedback.db`. `docker compose down` preserves this volume.

Docker port forwarding can change the TCP source address. The image enables a container-specific peer exception when binding to `0.0.0.0`. Container access therefore relies on the loopback publication and an isolated Compose network, alongside Host and browser checks. Keep unrelated containers off this network. Do not enable `FEEDBACK_AGENT_CONTAINER` for native deployments.

The HTTP health check does not test WebRTC. Validate that the actual browser can send and receive audio across the chosen network. There is no bundled TURN relay.

## Readiness and failure handling

| Signal | Interpretation | Operator action |
| --- | --- | --- |
| `GET /api/health` returns 200 | The HTTP process responds. | Check readiness separately. |
| `GET /api/ready` returns 200 | SQLite accepts a zero-row write against the report schema. | Check available disk space separately. |
| Readiness or reports return 503 | The database is unavailable or incompatible. | Check the directory, volume ownership, free space, locks, and backup. Preserve the original file. |
| A control request returns 403 | Host, peer, or browser origin failed the local policy. | Open the Studio through the published loopback URL. Check the exact client port. |
| A live session returns 409 | The chosen route lacks required configuration. | Check the OpenAI key and selected Krisp backend. Use Raw Mic if no cleaner is available. |
| HTTP 413 or 429 | Request size or start rate exceeded the limit. | Check client behavior and back off before retrying. |
| A stream returns 404 | The session is unknown or its replay history has expired. | Look up the saved report by session ID. |
| A call ends without a report | No caller speech was transcribed, or extraction or storage did not complete. | Check Feedback Reports, readiness, and the request ID in server logs. |

The server caps POST and PATCH bodies at 256 KiB. By default it allows 30 demo starts, 20 live reservations, and 20 offers per client in separate 60-second windows. Configure `FEEDBACK_AGENT_DEMO_RATE_LIMIT`, `FEEDBACK_AGENT_OFFER_RATE_LIMIT`, and `FEEDBACK_AGENT_RATE_WINDOW_SECONDS`. A zero count blocks that operation. The event bus keeps up to 256 recent session histories. Inactive streams close after 30 minutes without a new event.

Set `LOG_FORMAT=json` for application logs. The launcher records method, route template, status, request ID, and elapsed milliseconds. It disables duplicate access logs containing raw URLs and the default Pipecat debug sink. Keep logs private and avoid putting credentials or personal information in request IDs.

Before a restart, stop starting new calls and wait for **Saved**. Use SIGTERM or Ctrl+C. Shutdown disconnects peers and allows active media tasks up to five seconds to finish before cancellation. A forced stop can lose in-progress reports.

## Back up and restore reports

Choose a private local filesystem that supports hard links. The backup tool reads a consistent SQLite snapshot, including committed transactions in the write-ahead log. It checks the report table and SQLite integrity before publishing a new file. It refuses to overwrite an existing destination.

For a native installation with the default storage path, run the following from the repository root. Substitute the configured path if you changed `SQLITE_PATH`. Use a new filename for every snapshot.

```bash
.venv/bin/python -m scripts.backup_reports data/feedback.db "$HOME/.feedback-backups/before-upgrade.db"
```

For Compose, copy the database through SQLite inside the running container. The example writes a new snapshot to the persistent volume before transferring it to the host. Keep the local destination private.

```bash
umask 077
backup_dir=$(mktemp -d "$HOME/feedback-backup.XXXXXXXX")
docker compose exec -T feedback-studio python - /app/data/feedback.db /app/data/before-upgrade.db < scripts/backup_reports.py &&
  docker compose cp feedback-studio:/app/data/before-upgrade.db "$backup_dir/reports.db"
```

Test recovery into a fresh file. Use the backup path from the previous step and a free port. The following example starts a second, demo-only process with a separate copy of the database.

```bash
.venv/bin/python -m scripts.backup_reports "$HOME/.feedback-backups/before-upgrade.db" data/recovery.db &&
  OPENAI_API_KEY= KRISP_API_KEY= KRISP_VIVA_API_KEY= HOST=127.0.0.1 PORT=7866 \
  SQLITE_PATH=data/recovery.db make app
```

Verify `/api/ready`, compare `/api/feedback/stats` with the expected totals, and open a known report and its transcript. Stop the recovery process before promoting its database. To switch a native installation, point `SQLITE_PATH` at the verified copy and restart. Keep the original database and its sidecar files together until recovery is confirmed.

## Data lifecycle

The application keeps call audio in memory. Providers receive live audio according to the [selected route](../README.md#choose-an-audio-route). The report extractor also sends transcript text to OpenAI during live use. Provider retention is separate from local storage.

The SQLite database, exports, and backups are unencrypted application data and can contain personal or bystander speech in text form. Use protected storage, restrict exports, obtain appropriate permission before live calls, and decide retention and deletion procedures before collecting feedback. The application does not automatically expire stored reports or backups.
