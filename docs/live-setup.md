# Live setup

The $0 demo does not need this page. Come here when you want the browser microphone to reach OpenAI through Pipecat.

## 1. Install

```bash
make setup
cp .env.example .env
```

Edit `.env`. Do not commit it.

## 2. OpenAI

Set `OPENAI_API_KEY`.

`PIPELINE_MODE=modular` assembles:

- `OpenAISTTService` with `OPENAI_STT_MODEL` (default `gpt-4o-mini-transcribe`)
- `OpenAILLMService` with `OPENAI_LLM_MODEL` (default `gpt-4o-mini`)
- `OpenAIRealtimeTTSService` with `OPENAI_TTS_MODEL` and `OPENAI_TTS_VOICE` (defaults `gpt-realtime-2.1-mini` and `marin`)

That TTS service is still a text-to-speech stage. It is not the speech-to-speech session. Pipecat’s older HTTP TTS client is deprecated, so this repo does not use it.

`PIPELINE_MODE=realtime` assembles `OpenAIRealtimeLLMService` with `OPENAI_REALTIME_MODEL` (default `gpt-realtime-2.1`). Input transcription uses `OPENAI_STT_MODEL` so the report still receives caller text.

Model names change. Override the variables if your account expects a different id. The studio does not embed a key in the browser.

## 3. Krisp, if you want a cleaned route

Raw live calls skip Krisp. Isolation and split path do not.

### Cloud

```bash
KRISP_BACKEND=cloud
KRISP_API_KEY=your-master-key
```

The server mints a short-lived session token at `https://api.developers.krisp.ai/v2/sdk/tokens/session` and streams PCM to `wss://streaming.krisp.ai/voice-isolation`. The master key is only used for the token call. The token only authorizes the websocket handshake, so one socket serves the whole call and a new token is minted only if the socket has to be opened again. Frames are 30 ms of mono PCM, sent in batches so a long network round trip adds a fixed delay instead of a growing one. The cleaner rejects a response whose length does not match the input, so the VAD and STT stay aligned. The socket is closed when the call ends.

### Local VIVA

Install the Krisp VIVA Python wheel from the Krisp developer portal, then point at a voice-isolation model file:

```bash
KRISP_BACKEND=viva
KRISP_VIVA_API_KEY=your-sdk-key
KRISP_VIVA_FILTER_MODEL_PATH=/path/to/krisp-viva-model.kef
```

The adapter imports Pipecat’s `KrispVivaFilter` only when a frame is cleaned. If the SDK is missing, live Krisp routes fail with `IsolatorUnavailable` and the $0 demo still runs.

SDK 1.6.1 and later need the API key. The SDK is initialized by the filter. This process does not log the key.

## 4. Start

```bash
make live-agent
```

Open `http://127.0.0.1:7865`. Choose a route and a pipeline. **Start live WebRTC call** asks the browser for the microphone and posts an SDP offer to `/api/webrtc/offer`. ICE uses a public STUN server so a laptop and the local server can connect. This is a local peer connection, not a hosted media network.

When the caller hangs up, the runner reads the transcript observer and saves a feedback record. The SQLite file still has no audio column.

To prove the whole path with your keys, run `make test-e2e`. It places real WebRTC calls against a server on a free port with a temporary database, and leaves any server you already run alone.

## 5. If the live button stays disabled

| Studio message | Fix |
| --- | --- |
| Needs `OPENAI_API_KEY` | Put the key in `.env` and restart. |
| Needs a Krisp backend | Set `KRISP_BACKEND` to `cloud` or `viva` and the matching key or model path. Or pick the Raw route. |

`make app` starts even when the key is missing, so the demo keeps working. `make live-agent` exits immediately when the OpenAI key is missing.
