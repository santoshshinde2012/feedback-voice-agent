# Live microphone setup

[Documentation](README.md) · [Audio routing](architecture.md#audio-routing) · [Provider checks](testing.md#provider-checks) · [Operations](operations.md)

Live calls can incur provider charges. Every live route sends audio to OpenAI, and live report extraction sends transcript text to OpenAI. Krisp Cloud also receives microphone audio when selected for isolation. Use a private room, obtain permission from participants and check your [storage and retention procedures](operations.md#data-lifecycle) before collecting feedback.

For a walkthrough with no keys, microphone or provider traffic, [run a scripted interview](README.md#run-a-scripted-interview).

## Prepare the workstation

Use the native server first so you can test the microphone and WebRTC on the same machine. From the repository root, run the following with Python 3.12, Node.js 22.14+ with npm and Make. Skip `make setup` if the checkout is already built.

```bash
make setup PYTHON=python3.12
umask 077
test -e .env || cp .env.example .env
```

Edit the existing entries in `.env` with a local editor. Keep provider keys out of source control, browser code, screenshots and terminal history. Restrict access to any pre-existing file as well.

For the native server, exported environment variables override `.env`, which overrides [YAML defaults](../configs/default.yaml). An exported empty key can mask a value in the file. Restart the server after edits. `ENV_FILE` selects a file for the [provider test commands](testing.md#provider-checks) only.

## Choose an audio route

Set `OPENAI_API_KEY` in `.env` for every live configuration. Set `PIPELINE_MODE=modular` for the first call.

| Studio choice | `ISOLATION_ROUTE` | Turn detection | Audio sent to OpenAI | Additional setup |
| --- | --- | --- | --- | --- |
| Raw Mic | `raw` | Original | Original | None |
| Krisp Isolation | `krisp_isolation` | Cleaned | Cleaned | Cloud or local VIVA |
| Krisp Split Path | `krisp_split_path` | Cleaned | Original | Cloud or local VIVA |

**Start with Raw Mic** to check the browser, network and OpenAI account independently of Krisp. Set `ISOLATION_ROUTE=raw` and leave `KRISP_BACKEND=deterministic`. Raw Mic bypasses the cleaner. The deterministic cleaner is only available to demos.

The default route is Split Path. It preserves short answers that cleaning might suppress, but bystanders can still reach the speech model. **Both cleaned routes can pass through original audio** if the cleaner fails or falls behind. See [fallback behavior](architecture.md#when-cleaning-falls-behind).

### Krisp Cloud

Set these entries in `.env` and fill in `KRISP_API_KEY` with the Cloud master key. Use `krisp_isolation` for the route if both listeners should receive cleaned audio.

```dotenv
ISOLATION_ROUTE=krisp_split_path
KRISP_BACKEND=cloud
KRISP_API_KEY=
```

The [Cloud adapter](../src/feedback_agent/adapters/isolators/krisp_cloud.py) exchanges the master key for a session token over HTTPS at `api.developers.krisp.ai`. It uses that token to open a secure WebSocket to `streaming.krisp.ai`. A call reuses the socket for batches of mono audio. The adapter rejects a reply whose length differs from the input. Allow both destinations on a restricted network.

### Local VIVA

Install the licensed Krisp VIVA Python wheel into the same virtual environment as the server. Replace the example wheel and model paths with actual local files.

```bash
.venv/bin/python -m pip install /absolute/path/to/krisp_viva.whl
.venv/bin/python -m pip check
```

Set the SDK key and an absolute path to a readable voice-isolation model in `.env`.

```dotenv
ISOLATION_ROUTE=krisp_split_path
KRISP_BACKEND=viva
KRISP_VIVA_API_KEY=
KRISP_VIVA_FILTER_MODEL_PATH=/absolute/path/to/voice-isolation.kef
```

Only the cleaning stage runs locally. The [VIVA adapter](../src/feedback_agent/adapters/isolators/krisp_viva.py) loads the filter when processing audio. A nonempty model path is enough for the configuration indicator. Check that the SDK, license and model work in a live call. The standard container image does not bundle the proprietary wheel or model.

## Choose a pipeline

**Modular** (`modular`) uses separate speech-to-text, chat and text-to-speech stages. **OpenAI Realtime** (`realtime`) uses a speech-to-speech session and requests input transcription for reporting. Both use a separate extraction step after hang-up.

| Setting | Repository default | Used for |
| --- | --- | --- |
| `OPENAI_STT_MODEL` | `gpt-4o-mini-transcribe` | Caller transcription in both pipelines |
| `OPENAI_LLM_MODEL` | `gpt-4o-mini` | Modular chat and live report extraction in both pipelines |
| `OPENAI_TTS_MODEL` | `gpt-realtime-2.1-mini` | Modular speech synthesis |
| `OPENAI_TTS_VOICE` | `marin` | Modular speaking voice |
| `OPENAI_REALTIME_MODEL` | `gpt-realtime-2.1` | Realtime speech-to-speech session |

These values come from the [configuration template](../.env.example). Override them as needed for the models available to your account. The Studio can change the route and pipeline between calls.

## Make a call

Stop any previous server on the same port. Start the native server from the repository root.

```bash
make live-agent
```

This target exits with status 2 if `OPENAI_API_KEY` is missing. `make app` also supports live calls when configured and allows demo use without the key. **OpenAI key set** indicates that a key is present. It does not test credentials, model access, the selected cleaner or the network.

1. Open [Voice Studio](http://127.0.0.1:7865/). Confirm the route and pipeline, then choose **Live Mic** under **Input mode**. On phones, expand the row below the mode buttons to see the pipeline and route choices. Changing routes keeps your selected mode.
2. Select **Start Live Call**. The Studio reserves a session before requesting microphone access. Allow access within five minutes. Start a new call if the reservation expires.
3. Wait for the greeting. Give a short example with a product area, a score and an explicit answer about follow-up. Use **Mute** and **Unmute** to check the microphone controls.
4. Wait for the final caller words to appear in the transcript, then select **End**. Stay on the page until **Saved** appears. Leaving the Studio disconnects the call. The server needs at least one transcribed caller turn to create a report.
5. Select **View report** to open [Feedback Reports](http://127.0.0.1:7865/reports). Confirm the **Live** source and select **Show transcript**. Compare the score and permission with what you said. Live metrics include caller turns, agent turns, input frames and latency. If the call switched to raw audio, inspect `telemetry.failover_reason` in the **JSON** download.

## Troubleshoot a call

| Symptom | What to check |
| --- | --- |
| Only **Run $0 Demo Call** appears | Switch **Input mode** to **Live Mic**. |
| **Start Live Call** is disabled | Check the route and `GET /api/config`. Confirm `openai_configured` and, for a cleaned route, the selected backend and its configuration flag. Restart after changing `.env`. |
| Permission denied or no input | Allow microphone access for the exact Studio origin in the browser and OS. Check the selected input device and mute state. |
| The page loads but no audio flows | Test natively on loopback. The server uses `stun:stun.l.google.com:19302` for WebRTC negotiation. There is no bundled TURN relay. HTTP readiness cannot establish media connectivity. |
| The agent responds, but isolation failed | Check the JSON failover reason and the selected backend. Verify Cloud connectivity or the local SDK and model. A false flag cannot rule out brief raw passthrough. |
| No **Saved** confirmation | Check Feedback Reports again after extraction finishes. Verify [storage readiness](operations.md#readiness-and-failure-handling). Silence or a failed transcription can leave no report. |

For repeatable provider checks and generated-speech WebRTC calls, see [testing](testing.md). Those checks can also incur charges.
