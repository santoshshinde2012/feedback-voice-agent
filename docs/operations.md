# Operating Feedback Voice Agent

[Documentation](README.md) · [Live setup](live-setup.md) · [API](api.md) · [Testing](testing.md)

Run one server process for one trusted operator with a private SQLite database. This guide covers native and Docker Compose deployments. Run commands from the repository root in a POSIX shell.

## Deployment boundary

- Keep HTTP on loopback. Calls, events, reports and exports use the [local access policy](../src/feedback_agent/api/security.py). The Studio, health, readiness, configuration and OpenAPI schema are available to anyone who can reach the listener.
- Native deployments check the TCP peer and require a loopback Host (`127.0.0.1`, `localhost` or `[::1]`). Browser requests must use the same origin, including scheme and port, unless explicitly allowed.
- Leave `FEEDBACK_AGENT_CORS_ORIGINS` empty for the bundled Studio. For a separate trusted local client, list individual HTTP or HTTPS loopback origins separated by commas. Wildcards are unsupported. Each allowed client can read reports and start metered calls.
- Keep one worker. Reservations, active peers, event history and rate limits are process-local. Only saved reports survive restarts.
- Use a dedicated OS account and restrict access to the data directory. The native launcher uses a private file-creation mask. Check permissions on pre-existing files separately.

There are no user accounts, session ownership checks or tenant boundaries. Do not expose the listener through a public proxy or shared network. A shared service would need authentication, authorization, media network controls and a strategy for routing or sharing call state.

## Build and launch

### Native server

Use Python 3.12, Node.js 22.14+ with npm and Make. The native server is the simplest way to verify microphone calls.

```bash
make setup PYTHON=python3.12
make check
make app
```

Setup creates `.venv` using [Python constraints](../constraints.txt), installs the [web lockfile](../web/package-lock.json) with `npm ci` and builds `web/dist`. Rebuild after frontend changes and restart after backend or configuration changes. Use `make live-agent` to require an OpenAI key at startup.

| Native setting | Default | Purpose |
| --- | --- | --- |
| `HOST`, `PORT` | `127.0.0.1`, `7865` | HTTP listener |
| `SQLITE_PATH` | `data/feedback.db` | Persistent report database. Relative paths resolve from the working directory. |
| `DEMO_PACE_MS` | `280` | Delay between scripted steps unless overridden by a request |
| `FEEDBACK_AGENT_REQUIRE_LIVE` | Off | Exit at launch if enabled and the OpenAI key is missing |

Process variables override `.env`, then [YAML defaults](../configs/default.yaml) apply. See [live configuration](live-setup.md) for provider and model settings.

### Docker Compose

Use Docker with a Compose plugin that supports optional `env_file` entries and `up --wait`. Keep the default loopback publication and a private project network.

```bash
docker compose up --build --wait
docker compose ps
```

[Compose](../docker-compose.yml) reads the optional `.env` and fixes the container’s listener to `0.0.0.0:7865` and database to `/app/data/feedback.db`. Use `PORT=7866 docker compose up --build --wait` to change the host port. The [image](../Dockerfile) runs as UID 10001 with a read-only root filesystem under Compose. The project’s `feedback-data` volume holds the database. `docker compose down` preserves it. **Adding `--volumes` deletes the project’s named volumes.**

Docker forwarding can replace the client’s loopback address. The image enables a TCP peer exception with `FEEDBACK_AGENT_CONTAINER=1` and `HOST=0.0.0.0` together. Host and browser checks remain in place. Keep unrelated containers off this network and leave the container flag unset on native servers.

The image’s health check tests SQLite readiness over HTTP. Test actual browser audio separately. WebRTC connectivity depends on the network and the application includes no TURN relay.

## Readiness and failure handling

Run these checks in a second terminal. Change the port if needed. The second command includes the status line, request ID and body even on failure.

```bash
base=http://127.0.0.1:7865
curl -fsS "$base/api/health"
curl -sS -i "$base/api/ready"
```

| Signal | Action |
| --- | --- |
| Health returns `ok` | The HTTP process responds. Check readiness separately. |
| Readiness returns `ready` | SQLite accepted a zero-row write against the report schema and rolled it back. Monitor free space separately. |
| Readiness returns 503 or reports are unavailable | Check directory access, volume ownership, free space, locks and schema compatibility. Preserve the database and sidecar files before repair. |
| The Studio returns 503 with a missing bundle message | Rebuild `web/dist` and restart. In Compose, rebuild the image. |
| Control API returns 403 | Open the published loopback URL and check the exact browser origin. Avoid mixing `localhost` and `127.0.0.1`. |
| Starting a live call returns 409 | Confirm the selected route and backend in [live setup](live-setup.md#choose-an-audio-route). |
| A stream returns 404 | Try the [saved report](api.md#retrieve-and-export-reports). Replay history is bounded and lost on restart. |
| A call ends without a report | Check for transcribed caller speech, allow time for extraction, then check Feedback Reports, readiness and logs. |

Neither HTTP probe contacts providers. A successful probe cannot establish that the microphone works, that a model is available or that a full report will fit on disk.

### Request limits and logging

POST and PATCH bodies are capped at 256 KiB. The server counts starts per client address in separate sliding windows. Setting a count limit to zero blocks the corresponding operation. The window must be positive.

| Setting | Default | Applies to |
| --- | ---: | --- |
| `FEEDBACK_AGENT_DEMO_RATE_LIMIT` | 30 | Demo starts |
| `FEEDBACK_AGENT_OFFER_RATE_LIMIT` | 20 | Live reservations and POST offers, each with its own counter |
| `FEEDBACK_AGENT_RATE_WINDOW_SECONDS` | 60 | Window duration for all three counters |

For HTTP 413, reduce the request size. For 429, pause and check for duplicate starts or offer retries. See [API errors](api.md#errors-and-limits) for the response format.

Set `LOG_FORMAT=json` for structured application logs. The default is `text`. Use `x-request-id` to correlate responses with method, route template, status and elapsed time. Client IDs can contain up to 64 letters, digits, hyphens or underscores. The server generates a replacement for invalid or missing IDs. Keep personal details and keys out of these values. `x-response-time-ms` measures time until the response starts, so a short value on a stream says little about the duration of a call.

The launcher suppresses duplicate raw URL access logs and Pipecat’s default debug output. Restrict access to all remaining logs.

## Back up and restore reports

Use the [SQLite backup utility](../scripts/backup_reports.py) on a private local filesystem with hard-link support. It reads the source in read-only mode, includes committed data in the write-ahead log (WAL), checks the report table and runs SQLite `quick_check`. It publishes a new file with mode `0600` and refuses to overwrite a destination. The copy has a 60-second time budget. Investigate timeouts or disk errors before relying on a snapshot.

Choose **one** backup method. Both set `backup_dir` in the current shell and print the verified host path. Record the path, application revision and expected report count in a private location. If calls are arriving, the source totals can change after the snapshot.

### Back up a native database

Use the actual `SQLITE_PATH` if it differs from the default below. The running server can stay online.

```bash
umask 077
backup_dir=$(mktemp -d "$HOME/feedback-backup.XXXXXXXX") &&
  .venv/bin/python -m scripts.backup_reports data/feedback.db "$backup_dir/reports.db" &&
  printf 'Backup verified at %s\n' "$backup_dir/reports.db"
```

### Back up a Compose database

Use the running Compose project. This example requires `shasum` on the host. It creates a unique snapshot inside the data volume, copies it out, compares SHA-256 hashes and removes only that temporary snapshot after a match.

```bash
umask 077
backup_dir=$(mktemp -d "$HOME/feedback-backup.XXXXXXXX") && (
  set -eu
  snapshot="/app/data/${backup_dir##*/}.db"
  docker compose exec -T feedback-studio python - \
    /app/data/feedback.db "$snapshot" < scripts/backup_reports.py
  docker compose cp "feedback-studio:$snapshot" "$backup_dir/reports.db"
  remote=$(docker compose exec -T feedback-studio sha256sum "$snapshot")
  local_sum=$(shasum -a 256 "$backup_dir/reports.db")
  test "${remote%% *}" = "${local_sum%% *}"
  docker compose exec -T feedback-studio rm -- "$snapshot"
  printf 'Backup verified at %s\n' "$backup_dir/reports.db"
)
```

If the last line does not print the verified path, treat the host file as unverified. A failed copy can leave a temporary snapshot in the volume. Inspect the failure before removing any file.

### Restore into a separate native database

Use the same shell as the successful backup, or set `backup_dir` to the directory containing the verified `reports.db`. Either backup method works. Install the native dependencies first and choose a free port.

```bash
umask 077
recovery_dir=$(mktemp -d "$HOME/feedback-recovery.XXXXXXXX") &&
  .venv/bin/python -m scripts.backup_reports \
    "${backup_dir:?Set the backup directory}/reports.db" "$recovery_dir/feedback.db" &&
  printf 'Recovery database at %s\n' "$recovery_dir/feedback.db" &&
  FEEDBACK_AGENT_REQUIRE_LIVE=0 FEEDBACK_AGENT_CORS_ORIGINS= \
  OPENAI_API_KEY= KRISP_API_KEY= KRISP_VIVA_API_KEY= KRISP_VIVA_FILTER_MODEL_PATH= \
  HOST=127.0.0.1 PORT=7866 SQLITE_PATH="$recovery_dir/feedback.db" make app
```

Leave the recovery server running while you [verify the restored data](#verify-the-restored-data). Stop it with Ctrl+C before switching a native installation to the verified copy.

### Restore into a fresh Compose volume

Use a clean checkout without provider keys in `.env`. Set `backup_dir` as above. Choose a new Compose project and an unused port. The commands stream the private host file to the container’s non-root user and run the same verification utility before starting the service. Do not point these commands at the original project.

```bash
recovery_project="feedback-recovery-$(date +%s)"
(
  set -eu
  printf 'Recovery project is %s\n' "$recovery_project"
  docker compose -p "$recovery_project" run --rm --build -T --no-deps \
    feedback-studio sh -ec 'umask 077
      set -C
      cat > /app/data/incoming.db' < "${backup_dir:?Set the backup directory}/reports.db"
  docker compose -p "$recovery_project" run --rm -T --no-deps \
    feedback-studio sh -ec 'python - /app/data/incoming.db /app/data/feedback.db
      rm -f -- /app/data/incoming.db /app/data/incoming.db-shm /app/data/incoming.db-wal' \
    < scripts/backup_reports.py
  PORT=7866 docker compose -p "$recovery_project" up --wait
)
```

Keep the printed project name. After verification, `docker compose -p "$recovery_project" down` stops the recovery service and retains its separate volume. Use that same project name to start it again.

### Verify the restored data

In another terminal, use the recovery port. Do this before creating any new calls in the recovered database.

```bash
curl -fsS http://127.0.0.1:7866/api/ready
curl -fsS http://127.0.0.1:7866/api/feedback/stats
```

Confirm `ready` and compare totals with the snapshot. Open [recovered reports](http://127.0.0.1:7866/reports) and compare a known session, transcript, CSAT score and export with the source. Readiness alone can also pass on an empty database.

## Upgrade and rollback

1. Stop accepting calls and wait for **Saved**. Take a verified backup and record the running revision and configuration. Keep the original database, WAL and shared-memory sidecars together.
2. Stop the process with Ctrl+C or SIGTERM, or run `docker compose down`. The signaling adapter disconnects peers and gives media tasks up to five seconds to finish before cancellation. A forced stop can lose work.
3. Build and [test the target revision](testing.md). Check readiness and a known report before taking new calls. Test a new demo on a disposable database if operational totals must stay unchanged.
4. If verification fails, stop the new process. Restore the prior revision and configuration using a verified copy of the compatible database. For native recovery, point `SQLITE_PATH` at the recovered file. For Compose, use the verified recovery project. Preserve any newer reports for reconciliation.

## Data lifecycle

The application processes audio in memory. Live audio goes to OpenAI and, when selected for cleaning, Krisp Cloud. Live report extraction sends transcript text to OpenAI. Provider retention is separate from local storage.

SQLite, exports, log files and backups can contain sensitive details, including bystander speech in text form. The application does not encrypt the report database or automatically expire reports and backups. Use protected storage, limit access, agree on retention before interviews and include exported and recovered copies in deletion procedures.
