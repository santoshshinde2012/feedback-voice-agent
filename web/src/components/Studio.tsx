import { useState } from "react";
import { openLiveSession, startDemo, streamSession } from "../api";
import { startLiveCall } from "../live/call";
import type { FeedbackRecord, PipelineId, RouteId, StudioConfig, Telemetry, TranscriptTurn } from "../types";
import { Counters, Transcript } from "./Transcript";

const emptyTelemetry = {
  leaked: 0,
  bargeIns: 0,
  clipped: 0,
  turns: 0,
};

export function Studio({
  config,
  route,
  pipeline,
  onRoute,
  onPipeline,
  onSaved,
}: {
  config: StudioConfig;
  route: RouteId;
  pipeline: PipelineId;
  onRoute: (route: RouteId) => void;
  onPipeline: (pipeline: PipelineId) => void;
  onSaved: (record: FeedbackRecord) => void;
}) {
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [counters, setCounters] = useState(emptyTelemetry);
  const [status, setStatus] = useState("Idle");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [liveCall, setLiveCall] = useState<{ disconnect: () => Promise<void> } | null>(null);

  const routeInfo = config.routes.find((item) => item.route === route);
  const liveReason = liveBlocker(config, route);

  async function runDemo() {
    setBusy(true);
    setError("");
    setTurns([]);
    setCounters(emptyTelemetry);
    setStatus("Starting the $0 demo");
    const controller = new AbortController();
    try {
      const { sessionId } = await startDemo({
        route,
        pipeline,
        paceMs: config.demo_pace_ms,
      });
      await streamSession(
        sessionId,
        (event) => {
          if (event.kind === "turn") {
            const turn = event.payload.turn as TranscriptTurn;
            setTurns((current) => [...current, turn]);
            setCounters((current) => ({ ...current, turns: current.turns + 1 }));
          }
          if (event.kind === "telemetry") {
            const telemetry = event.payload as unknown as Telemetry;
            setCounters({
              leaked: telemetry.leaked_background_words,
              bargeIns: telemetry.false_barge_ins,
              clipped: telemetry.clipped_words,
              turns: telemetry.caller_turns + telemetry.agent_turns + telemetry.bystander_turns,
            });
          }
          if (event.kind === "error") {
            setError(String(event.payload.message ?? "The demo failed."));
          }
        },
        controller.signal,
      );
      const saved = await fetch(`/api/feedback/${sessionId}`).then(
        (response) => response.json() as Promise<FeedbackRecord>,
      );
      onSaved(saved);
      setStatus(`Saved ${saved.session_id.slice(0, 8)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The demo failed.");
      setStatus("Demo failed");
    } finally {
      setBusy(false);
    }
  }

  async function runLive() {
    setBusy(true);
    setError("");
    setTurns([]);
    setStatus("Opening a live session");
    try {
      const opened = await openLiveSession({ route, pipeline });
      const call = await startLiveCall({
        sessionId: opened.sessionId,
        route,
        pipeline,
        onState: setStatus,
        onUserText: (text) => pushLive("caller", text, route, pipeline),
        onBotText: (text) => pushLive("agent", text, route, pipeline),
      });
      setLiveCall(call);
      setStatus("Live microphone connected");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The live call did not start.");
      setStatus("Live call unavailable");
      setBusy(false);
    }
  }

  function pushLive(role: TranscriptTurn["role"], text: string, routeId: RouteId, pipelineId: PipelineId) {
    setTurns((current) => [
      ...current,
      {
        turn_index: current.length,
        role,
        text,
        leaked_background: [],
        clipped_words: [],
        false_barge_in: false,
        clipped: false,
        route: routeId,
        pipeline_mode: pipelineId,
      },
    ]);
    setCounters((current) => ({ ...current, turns: current.turns + 1 }));
  }

  async function hangUp() {
    if (liveCall) {
      await liveCall.disconnect();
      setLiveCall(null);
    }
    setBusy(false);
    setStatus("Call ended. The report is saved from the finalized text.");
  }

  return (
    <div className="studio">
      <section className="choices">
        <h2>Isolation route</h2>
        <div className="choice-row">
          {config.routes.map((item) => (
            <button
              key={item.route}
              type="button"
              className={item.route === route ? "choice selected" : "choice"}
              onClick={() => onRoute(item.route)}
            >
              <strong>{item.title}</strong>
              <span>{item.best_for}</span>
            </button>
          ))}
        </div>
        <h2>OpenAI pipeline</h2>
        <div className="choice-row">
          {config.pipelines.map((item) => (
            <button
              key={item.pipeline}
              type="button"
              className={item.pipeline === pipeline ? "choice selected" : "choice"}
              onClick={() => onPipeline(item.pipeline)}
            >
              <strong>{item.title}</strong>
              <span>{item.cost}</span>
            </button>
          ))}
        </div>
        <div className="actions">
          <button type="button" className="primary" disabled={busy} onClick={() => void runDemo()}>
            Run $0 demo call
          </button>
          {liveCall ? (
            <button type="button" className="ghost" onClick={() => void hangUp()}>
              End live call
            </button>
          ) : (
            <button type="button" className="ghost" disabled={busy || liveReason !== ""} onClick={() => void runLive()}>
              Start live WebRTC call
            </button>
          )}
        </div>
        {liveReason ? <p className="hint">{liveReason}</p> : null}
        {error ? <p className="error">{error}</p> : null}
        <p className="status">{status}</p>
      </section>

      <section className="compare">
        <h2>What each route hears</h2>
        <table>
          <thead>
            <tr>
              <th>Route</th>
              <th>VAD hears</th>
              <th>STT hears</th>
              <th>Barge-in</th>
              <th>Short answers</th>
            </tr>
          </thead>
          <tbody>
            {config.routes.map((item) => (
              <tr key={item.route} className={item.route === route ? "selected" : ""}>
                <td>{item.title}</td>
                <td>{item.vad_hears}</td>
                <td>{item.stt_hears}</td>
                <td>{item.barge_in}</td>
                <td>{item.short_answers}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {routeInfo ? <p className="hint">{routeInfo.best_for}</p> : null}
      </section>

      <section className="live-panel">
        <div className="panel-head">
          <h2>Call</h2>
          <Counters {...counters} />
        </div>
        <Transcript turns={turns} />
        <ul className="legend">
          <li>
            <mark className="leak">Highlighted</mark> words came from someone other than the caller.
          </li>
          <li>
            <mark className="clip">Struck words</mark> were clipped before transcription.
          </li>
          <li>A false barge-in badge means background speech cut the agent off.</li>
        </ul>
      </section>
    </div>
  );
}

function liveBlocker(config: StudioConfig, route: RouteId): string {
  if (!config.openai_configured) {
    return "Live calls need OPENAI_API_KEY. The $0 demo runs without it.";
  }
  if (route === "raw") {
    return "";
  }
  const cloudReady = config.krisp_backend === "cloud" && config.krisp_cloud_configured;
  const vivaReady = config.krisp_backend === "viva" && config.krisp_viva_configured;
  if (cloudReady || vivaReady) {
    return "";
  }
  return "This route needs KRISP_BACKEND=cloud with KRISP_API_KEY, or KRISP_BACKEND=viva with a VIVA model path. The demo still simulates it for $0.";
}
