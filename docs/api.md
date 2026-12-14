# Local API reference

[Documentation](README.md) · [Live setup](live-setup.md) · [Operations](operations.md) · [OpenAPI on the running server](http://127.0.0.1:7865/openapi.json)

Use the Studio and API on the same loopback origin. The default base URL is `http://127.0.0.1:7865`. The server has no login or per-user permissions. Access to call, event and report endpoints is restricted by [local access checks](operations.md#deployment-boundary).

The examples use `curl` and the project’s Python environment from the repository root. Start `make app` in another terminal first. Run the examples in order in a second shell. They create two scripted reports in the running server’s database without contacting providers. To keep them out of existing statistics, use a [temporary database](testing.md#test-a-clean-studio).

## Inspect the server

```bash
base=http://127.0.0.1:7865
curl -fsS "$base/api/health"
curl -fsS "$base/api/ready"
curl -fsS "$base/api/config" | .venv/bin/python -m json.tool
```

| Public request | Response |
| --- | --- |
| `GET /api/health` | HTTP 200 with `{"status":"ok"}` when the process responds |
| `GET /api/ready` | HTTP 200 with `{"status":"ready"}` or HTTP 503 with `{"status":"degraded"}` after checking SQLite |
| `GET /api/config` | Studio defaults, configuration flags, routes, pipeline plans, budget descriptions and local storage readiness |
| `GET /openapi.json` | Generated route and request schemas |

`live_ready` mirrors `openai_configured`. A true flag cannot establish model access or connectivity. `webrtc_ready` is always true in the configuration response. It performs no connectivity check. Use a real call to verify audio.

## Create a demo report

`POST /api/demo/sessions` accepts a JSON object. Extra fields are rejected. The required `route` and `pipeline` values are also used for live reservations.

| Field | Accepted values | Default |
| --- | --- | --- |
| `route` | `raw`, `krisp_isolation`, `krisp_split_path` | Required |
| `pipeline` | `modular`, `realtime` | Required |
| `scenario_id` | `noisy_cafe`, `open_office`, `quiet_checkout` | `noisy_cafe` |
| `pace_ms` | Integer from 0 to 10000, or `null` for the configured delay | `DEMO_PACE_MS`, normally 280 |
| `wait` | Boolean | `false` |

Set `wait` to `true` to return the saved report in the same HTTP 200 response. A zero delay is useful for tests.

```bash
curl -fsS "$base/api/demo/sessions" \
  -H 'Content-Type: application/json' \
  -d '{"route":"krisp_split_path","pipeline":"modular","pace_ms":0,"wait":true}' |
  .venv/bin/python -m json.tool
```

Expect `status` equal to `done`, a new `session_id` and a `feedback` object with `product_area` equal to `login` and `csat_score` equal to 4. Repeating the POST creates another session.

## Follow an event stream

Omit `wait` for background playback. The initial HTTP 200 response contains `session_id` and `status` equal to `running`. Use `GET /api/demo/sessions/{session_id}/events` to read server-sent events (SSE). Keep `base` and `session_id` in the same shell for the report examples.

```bash
session_id=$(curl -fsS "$base/api/demo/sessions" \
  -H 'Content-Type: application/json' \
  -d '{"route":"raw","pipeline":"realtime","scenario_id":"open_office","pace_ms":100}' |
  .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["session_id"])')
curl -fsSN "$base/api/demo/sessions/$session_id/events"
```

Each message has an `event` name and a JSON `data` line, followed by a blank line. A background demo starts with a queued event like this one.

```text
event: status
data: {"session_id":"example","kind":"status","payload":{"state":"queued"}}

```

| Event | Payload and client action |
| --- | --- |
| `status` | Background demos progress from `queued` to `running`. A live reservation starts in `live`. |
| `turn` | Append `payload.turn` to the demo transcript. Use `turn_index` to recognize repeats. |
| `telemetry` | Replace the displayed counters with the current `payload`. The values are cumulative. |
| `done` | The report has been saved. Close the stream and fetch the report by session ID. |
| `error` | Stop listening and display `payload.message`. A failed call may have no report. |

The server closes the stream after a terminal event. A browser `EventSource` client should also call `close()` to prevent automatic replay. Reconnecting replays the available history from the beginning. There is no `Last-Event-ID` cursor. Idle connections receive a keep-alive comment about every 15 seconds and close after 30 minutes without a new event.

The process retains up to 256 recent session histories. A restart or eviction can produce HTTP 404 even when the report is still in SQLite. Try the report endpoint before starting a new session. Live IDs also work on this events route for status and completion. The Studio receives live conversation updates over the Pipecat connection.

## Retrieve and export reports

| Request | Result |
| --- | --- |
| `GET /api/feedback/{session_id}` | One saved record as a JSON object |
| `GET /api/sessions/{session_id}` | Alias used by the live Studio after disconnect |
| `GET /api/feedback/{session_id}/export.json` | Complete record as a downloadable JSON file |
| `GET /api/feedback/{session_id}/export.md` | Human-readable report with transcript and selected telemetry |
| `GET /api/sessions/export.csv` | Filtered report summaries and metrics, without full transcripts |

This example uses the ID from the stream and a new private directory for downloads.

```bash
umask 077
export_dir=$(mktemp -d "$HOME/feedback-export.XXXXXXXX") &&
  curl -fsS "$base/api/feedback/$session_id" -o "$export_dir/report.json" &&
  curl -fsS "$base/api/feedback/$session_id/export.md" -o "$export_dir/report.md" &&
  curl -fsS "$base/api/feedback/$session_id/export.json" -o "$export_dir/download.json" &&
  curl -fsS "$base/api/sessions/export.csv?route=raw&q=reporting" -o "$export_dir/sessions.csv" &&
  printf 'Saved reports in %s\n' "$export_dir"
```

The [record schema](../src/feedback_agent/domain/models.py) includes `session_id`, `created_at`, `source` (`demo` or `live`), `route_mode`, `pipeline_mode`, `csat_score` (1–5), `sentiment`, `product_area`, `summary`, `highlights`, `pain_points`, `action_items` and `follow_up_permitted`. Each `transcript` turn has a zero-based `turn_index`, a `role` and `text`. Inspect `telemetry` for counters, latency and [cleaner fallback](architecture.md#when-cleaning-falls-behind).

### Search and statistics

`GET /api/feedback` returns `{"sessions":[...]}` with the newest matching records first. The CSV route accepts the same parameters. Filters are combined before applying the limit.

```bash
curl -fsS --get "$base/api/feedback" \
  --data-urlencode 'q=reporting' --data-urlencode 'route=raw' \
  --data-urlencode 'pipeline=realtime' --data-urlencode 'sentiment=positive' \
  --data-urlencode 'limit=5' | .venv/bin/python -m json.tool
curl -fsS "$base/api/feedback/stats"
```

| Parameter | Behavior |
| --- | --- |
| `q` | Takes the first 80 characters, trims whitespace and matches a case-insensitive substring of summary, product area or transcript text |
| `route`, `pipeline` | Exact values from the [demo request](#create-a-demo-report) |
| `sentiment` | `positive`, `mixed`, `neutral` or `negative` |
| `limit` | Clamped to 1–200. Defaults to 50 for JSON and 200 for CSV. There is no offset or cursor. |

`GET /api/feedback/stats` always covers all saved calls. It returns `total_calls`, `average_csat`, `positive_sentiment_pct` and `barge_ins_prevented`. The last value sums `frames_suppressed` from scripted demos only. A CSV export can be incomplete for large datasets. Use a [SQLite backup](operations.md#back-up-and-restore-reports) for recovery.

## Live signaling

Negotiating a live call can trigger metered provider traffic. Use [live setup](live-setup.md) first. The [browser adapter](../web/src/api/live.ts) implements the Studio flow.

1. **Reserve a session.** Send `POST /api/live/sessions` with `route` and `pipeline` only. The JSON response includes `session_id` and `offer_path` equal to `/api/webrtc/offer`. Start the offer within five minutes. A reservation alone has no transcript.
2. **Exchange descriptions.** Send `POST /api/webrtc/offer` with `type` equal to `offer`, nonempty `sdp` generated by the WebRTC client and a `request_data` object containing the reserved `session_id`. The server also accepts `requestData`. Explicit route and pipeline values in that object override the reservation, then server defaults apply. Omitting the ID starts a fresh session.
3. **Keep the returned IDs.** Apply the SDP answer and retain `session_id` for the report and `pc_id` for the peer. Use the current `pc_id` when renegotiating. A successful restart may return a replacement peer ID for the same session.
4. **Send additional ICE candidates if needed.** `PATCH /api/webrtc/offer` takes `pc_id` and a `candidates` array. Each candidate carries `candidate`, `sdpMid` and `sdpMLineIndex`. The snake-case spellings `sdp_mid` and `sdp_mline_index` also work. Success returns `{"status":"ok"}`.
5. **Disconnect the peer** to end the call. Wait for `done` or retry report lookup for a bounded period on 404 while extraction runs. At least one transcribed caller turn is required for a report.

Audio travels over WebRTC. The HTTP endpoints handle signaling and session state. See [call ownership](architecture.md#live-call-lifecycle) for retry and teardown behavior.

## Errors and limits

Control API errors normally have the following shape. Match `request_id` to the `x-request-id` response header and server log. Readiness has its own status body, and failures on an open stream use SSE events.

```json
{
  "error": "not_found",
  "code": "not_found",
  "detail": "No feedback for that session.",
  "request_id": "example-request"
}
```

| HTTP | Code | Client action |
| --- | --- | --- |
| 400 | `bad_request` | Check the signaling object, reservation and current peer ID. |
| 403 | `local_only` | Check the loopback host and exact browser origin. |
| 404 | `not_found` | Check the ID, whether the report has been saved and whether event history is still available. |
| 405 | `method_not_allowed` | Use the documented HTTP method. |
| 409 | `not_configured` | Configure the required provider or choose an available route. |
| 413 | `payload_too_large` | Keep POST and PATCH bodies within 256 KiB. |
| 422 | `validation_error` | Check required fields, enum values, unknown fields and filters. |
| 429 | `rate_limited` | Pause before starting a new session or offer. |
| 500 | `internal_error` | Inspect the request ID in private server logs before retrying. |
| 503 | `unavailable` | Check storage readiness and the database directory. |

See [operator settings](operations.md#request-limits-and-logging) for rate windows and logging. The [routers](../src/feedback_agent/api/routers) and [error mapping](../src/feedback_agent/api/errors.py) define the wire behavior.
