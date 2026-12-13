# Architecture

The agent is a small set of layers. Arrows point inward. A use case never constructs a Krisp client, an OpenAI client, or a SQLite connection. The composition root in `bootstrap/container.py` does that once.

```
browser  -->  api/  -->  application/  -->  ports/  <--  adapters/
                              |                |
                              v                v
                           domain/  <-------- domain/
```

`domain/` imports nothing else in this package. `ports/` imports `domain/` only. `application/` imports `domain/` and `ports/` only. `api/` imports `application/`, `domain/`, and `ports/` only. `bootstrap/` is the only place that constructs Krisp, OpenAI, SQLite, and Pipecat objects and hands them to use cases. `tests/test_architecture.py` parses every file and fails the build if that direction is broken.

## Single responsibility

| Folder | Owns | Does not own |
| --- | --- | --- |
| `domain/` | `FeedbackRecord`, `TranscriptTurn`, `CallTelemetry`, `IsolationRoute`, `VoicePipelineMode`, `hear_span` | HTTP, Pipecat, OpenAI, Krisp, SQLite |
| `ports/` | `AudioIsolator`, `VoiceCleaner`, `VoicePipelineStrategy`, `FeedbackExtractor`, `FeedbackReader`, `FeedbackWriter`, `SessionEventPublisher`, `ChatClient` | How any of those are implemented |
| `adapters/isolators/` | Raw pass-through, deterministic $0 cleaner, Krisp Cloud, Krisp VIVA, mirrored and split routes, `IsolatorRegistry` | When to save a report |
| `adapters/pipelines/` | Scripted demo replies and the OpenAI text strategy, `PipelineRegistry` | WebRTC |
| `adapters/extractors/` | Rule extractor and the OpenAI JSON extractor, plus a fallback that tries one then the other | Storage |
| `adapters/storage/` | SQLite and an in-memory store with the same methods | Extraction |
| `adapters/pipecat_runtime/` | Pipeline assembly, the route processor, the transcript observer, the WebRTC runner | Domain rules |
| `application/` | `DemoFeedbackUseCase`, `LiveFeedbackUseCase`, `LiveOfferService`, `FeedbackQueryUseCase`, `FeedbackExportUseCase` | Vendor SDKs |
| `api/` | JSON, server-sent events, static `web/dist`, loopback checks, rate limit, security headers | Business rules and vendor SDKs |
| `bootstrap/` | YAML, environment, and wiring | Request handling |

## Open/closed

`IsolatorRegistry.register_cleaner` and `PipelineRegistry.register` are the extension points. `DemoFeedbackUseCase.run` asks the registry for a route and a pipeline mode. Adding a cleaner is a new class plus one `register_cleaner` call in the composition root.

The three routes are wrappers, not copies of the Krisp client:

- `RawPassThroughIsolator` returns the same frame for VAD and STT.
- `MirroredIsolator` sends the cleaner’s output to both listeners. Short speech that the cleaner silences is marked clipped.
- `SplitPathIsolator` sends cleaned audio to VAD and the original frame to STT. Clipping is forced off, because STT still has the caller’s samples.

Krisp Cloud and Krisp VIVA both implement `VoiceCleaner`. The wrappers do not mention either one.

## Liskov substitution

A contract test builds every isolator, extractor, pipeline strategy, and repository it can construct without a paid API, then asserts the same behavior:

- Isolators keep the sample rate and the sample count. Raw output matches the input. Isolation gives VAD and STT the same bytes. Split path gives STT the original bytes. Every cleaner and every isolator implements `connect` and `aclose`. When there is nothing to open or close, they return. The live runner closes the isolator after every call, so a Krisp Cloud socket or a VIVA filter never outlives its call. A frame whose shape does not match the input raises `IsolatorUnavailable`.
- Extractors, given one transcript that contains a score of four, a login freeze, a transfer compliment, a follow-up request, and a leaked “4821”, all return CSAT 4, product area `login`, mixed sentiment, follow-up allowed, and a summary that does not repeat the leaked number.
- Pipeline strategies return a non-empty reply and a stage list that matches `domain/catalog.py`. Modular plans include `stt`, `llm`, and `tts`. Realtime plans include `realtime` and not those separate stages.
- Repositories round-trip a record, list newest `created_at` first, and never persist an audio key.

The deterministic cleaner is the one that *models* barge-in and clipping. That behavior is an extra test, not a requirement of the Cloud or VIVA doubles, which only have to honor the shape contract.

## Interface segregation

Read and write are different protocols. The export use case depends on the query use case, which depends only on `FeedbackReader`. The demo use case depends on `FeedbackWriter` and does not list old sessions. `VoiceCleaner` is smaller than `AudioIsolator`: it cleans one frame. The route decides who hears it. `ChatClient` is text-only, so the extractor and the strategy tests never open a realtime socket. `StudioSnapshot` is the settings the studio may show. `HttpPolicy` is CORS and rate limits. The SQLite path stays on the composition root and is not part of either protocol.

## Dependency inversion

Use-case constructors take the protocols (and the small factory protocols). Tests pass an in-memory repository and the deterministic cleaner. The live runner is an adapter that calls `LiveFeedbackUseCase.finalize` with text turns after the Pipecat worker stops. The use case does not know that Pipecat existed.

## Audio paths inside Pipecat

`build_feedback_pipeline` is the live assembly. Offline tests construct it with a dummy API key and no WebRTC connection, so nothing dials OpenAI.

Order for the modular pipeline:

`transport.input` → `RouteAudioProcessor` → `OpenAISTTService` → user aggregator (VAD) → `OpenAILLMService` → `OpenAIRealtimeTTSService` → `transport.output` → assistant aggregator

Order for the realtime pipeline:

`transport.input` → `RouteAudioProcessor` → user aggregator (VAD) → `OpenAIRealtimeLLMService` → `transport.output` → assistant aggregator

`RouteAudioProcessor` calls `AudioIsolator.isolate`:

- **Raw** forwards each microphone frame at once.
- On the Krisp routes a background worker cleans everything that arrived since its last request in one batch of whole 30 ms chunks. A cloud cleaner that answers in about a quarter of a second then adds a fixed delay instead of falling further behind with every 20 ms frame. Frames are released in order once their cleaned samples are back.
- **Split** releases the original frame, so STT (or the realtime model) hears the caller plus the room, and publishes the cleaned copy for `SplitPathVADAnalyzer`. VAD and STT stay aligned on the same delay, and Krisp is not called a second time for the same samples.
- **Isolation** releases the frame with the cleaned bytes in place of the original, so every later stage hears the cleaned stream.
- A network spike that leaves the cleaner a few seconds behind releases the held frames unchanged, and cleaning resumes on the next audio. One slow reply costs a moment of raw audio, not the rest of the call.
- If the cleaner raises, or stays stuck far behind, held frames are released unchanged and the rest of the call is raw. The report records it as a failover.

Turn detection uses Pipecat's bundled Silero model, so nothing is downloaded. On the split path it scores the Krisp-cleaned copy, so background noise that Krisp removes does not open a turn.

A `TranscriptObserver` keeps finalized text only. Input audio frames are not copied into the feedback record.

## Privacy

- The SQLite table stores a JSON document of the feedback record plus a few indexed columns. The save path rejects a payload that contains `pcm16`.
- `data/feedback.db` is git-ignored.
- Demo events carry turns and counters, not samples.
- Config logging prints whether a key is present, never the key. A logging filter redacts `sk-...`, `Bearer`, and `api-key` values if one is interpolated anyway.
- The studio and the control API bind to loopback by default. Cross-site browser requests are rejected.

## $0 demo versus live

`DemoFeedbackUseCase` always asks the registry for `KrispBackend.DETERMINISTIC`, then walks one of three scripts (`noisy_cafe`, `open_office`, `quiet_checkout`). The audio route stays a separate argument. Deterministic isolation latency in those reports is a labeled modeled constant. A live Krisp cleaner records the measured `time.perf_counter()` duration instead. Each span becomes a PCM frame with labels (`background`, `short`, `speech`). The deterministic cleaner silences background and short frames. `hear_span` turns that into leaked words, clipped words, or a false barge-in. The scripted pipeline supplies the agent lines, including an apology after a false barge-in, so the raw route sounds different from the other two. The rule extractor writes the report. No socket is opened.

`LiveFeedbackUseCase` refuses to open a session until `OPENAI_API_KEY` is set, and refuses a Krisp route until `KRISP_BACKEND` is `cloud` or `viva` with the matching credential. The Pipecat runner finalizes the same record shape.

If Krisp times out, cannot be reached, or returns a frame whose shape does not match the input, `FailoverIsolator` keeps the session on raw audio. Each request gets a steady-state budget plus the length of the audio it carries. The report stays on the route the caller picked and sets `failover_to_raw` in telemetry.

HTTP errors use one envelope: `error`, `code`, `detail`, and `request_id`. Logs include the request id and never the API key or the audio bytes. SQLite runs in WAL mode with indexes on `created_at`, `route_mode`, and `sentiment`. `GET /api/feedback` filters with bound parameters.
