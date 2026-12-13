import { Mic, MicOff, Phone, PhoneOff, Radio } from "lucide-react";
import { useEffect, useState } from "react";
import { openLiveSession, startDemo, streamSession } from "../api";
import { startLiveCall, type LiveCall } from "../live/call";
import type { CallState, FeedbackRecord, PipelineId, RouteId, StudioConfig, Telemetry, TranscriptTurn } from "../types";
import { Transcript } from "./Transcript";

const idleCounters = { leaked: 0, bargeIns: 0, clipped: 0, turns: 0 };

export function Studio({
  config,
  route,
  pipeline,
  onRoute,
  onPipeline,
  onSaved,
  notify,
}: {
  config: StudioConfig;
  route: RouteId;
  pipeline: PipelineId;
  onRoute: (route: RouteId) => void;
  onPipeline: (pipeline: PipelineId) => void;
  onSaved: (record: FeedbackRecord) => void;
  notify: (message: string) => void;
}) {
  const [mode, setMode] = useState<"demo" | "live">("demo");
  const [state, setState] = useState<CallState>("idle");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [counters, setCounters] = useState(idleCounters);
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [live, setLive] = useState<LiveCall | null>(null);
  const [guidance, setGuidance] = useState("");
  const liveReason = liveBlocker(config, route);
  const running = state === "connecting" || state === "listening" || state === "speaking" || state === "extracting";

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  async function runDemo() {
    setGuidance("");
    setTurns([]);
    setCounters(idleCounters);
    setSeconds(0);
    setState("connecting");
    const controller = new AbortController();
    try {
      const { sessionId } = await startDemo({ route, pipeline, paceMs: config.demo_pace_ms });
      setState("listening");
      await streamSession(
        sessionId,
        (event) => {
          if (event.kind === "turn") {
            const turn = event.payload.turn as TranscriptTurn;
            setTurns((current) => [...current, turn]);
            setState(turn.role === "agent" ? "speaking" : "listening");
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
            setState("error");
            setGuidance(String(event.payload.message ?? "The demo call failed."));
          }
        },
        controller.signal,
      );
      setState("extracting");
      const saved = (await fetch(`/api/feedback/${sessionId}`).then((response) => response.json())) as FeedbackRecord;
      onSaved(saved);
      setState("saved");
      notify("Report saved");
    } catch (error) {
      setState("error");
      setGuidance(error instanceof Error ? error.message : "The demo call failed.");
    }
  }

  async function runLive() {
    if (liveReason) {
      setGuidance(liveReason);
      return;
    }
    setGuidance("");
    setTurns([]);
    setCounters(idleCounters);
    setSeconds(0);
    setState("connecting");
    try {
      const opened = await openLiveSession({ route, pipeline });
      const call = await startLiveCall({
        sessionId: opened.sessionId,
        route,
        pipeline,
        onState: (next) => setState(next === "connected" ? "listening" : next === "error" ? "error" : "idle"),
        onUserText: (text) => pushLive("caller", text),
        onBotText: (text) => pushLive("agent", text),
      });
      setLive(call);
      setState("listening");
    } catch (error) {
      setState("error");
      const message = error instanceof Error ? error.message : "The live call did not start.";
      setGuidance(message.includes("Permission") || message.includes("NotAllowed")
        ? "The browser blocked the microphone. Allow microphone access and try again."
        : message);
    }
  }

  function pushLive(role: TranscriptTurn["role"], text: string) {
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
        route,
        pipeline_mode: pipeline,
      },
    ]);
    setCounters((current) => ({ ...current, turns: current.turns + 1 }));
    setState(role === "agent" ? "speaking" : "listening");
  }

  async function endCall() {
    if (live) {
      await live.disconnect();
      setLive(null);
    }
    setState("saved");
    notify("Call ended");
  }

  function toggleMute() {
    const next = !muted;
    setMuted(next);
    live?.setMicEnabled(!next);
    if (mode === "demo") notify("The demo call does not use your microphone.");
  }

  return (
    <div className="workspace">
      <header className="page-head">
        <div>
          <p className="eyebrow">Feedback Studio</p>
          <h1>Hear the caller. Keep the notes.</h1>
        </div>
        <div className="segment" role="group" aria-label="Call mode">
          <button type="button" className={mode === "demo" ? "on" : ""} onClick={() => setMode("demo")}>
            $0 Demo Mode
          </button>
          <button type="button" className={mode === "live" ? "on" : ""} onClick={() => setMode("live")}>
            Live WebRTC Call
          </button>
        </div>
      </header>

      <section className="controls" aria-label="Call setup">
        <fieldset>
          <legend>Isolation route</legend>
          <div className="choice-grid">
            <RouteButton id="krisp_split_path" title="Krisp Split Path" note="Recommended" selected={route} onSelect={onRoute} />
            <RouteButton id="krisp_isolation" title="Krisp Isolation" note="Clean both paths" selected={route} onSelect={onRoute} />
            <RouteButton id="raw" title="Raw Audio" note="No isolation" selected={route} onSelect={onRoute} />
          </div>
        </fieldset>
        <fieldset>
          <legend>OpenAI pipeline</legend>
          <div className="choice-grid">
            <PipelineButton id="modular" title="STT + LLM + TTS" note="Default" selected={pipeline} onSelect={onPipeline} />
            <PipelineButton id="realtime" title="Realtime Speech-to-Speech" note="Lowest latency" selected={pipeline} onSelect={onPipeline} />
          </div>
        </fieldset>
      </section>

      <div className="stage-grid">
        <section className="card stage" aria-label="Call stage">
          <div className={running ? "orb live" : "orb"} aria-hidden="true">
            <span className="ring" />
            <Radio size={28} />
            <div className="wave">
              {Array.from({ length: 12 }, (_, index) => (
                <i key={index} style={{ animationDelay: `${index * 0.08}s` }} />
              ))}
            </div>
          </div>
          <p className="state" role="status" aria-live="polite">{labelState(state)}</p>
          <p className="timer" aria-label="Call timer">{formatTime(seconds)}</p>
          <div className="stage-actions">
            {mode === "demo" ? (
              <button type="button" className="primary" disabled={running} onClick={() => void runDemo()}>
                <Phone size={16} /> Start demo call
              </button>
            ) : (
              <button type="button" className="primary" disabled={running || liveReason !== ""} onClick={() => void runLive()}>
                <Phone size={16} /> Start live call
              </button>
            )}
            <button type="button" className="ghost" onClick={toggleMute} aria-pressed={muted} disabled={!running && !live}>
              {muted ? <MicOff size={16} /> : <Mic size={16} />} {muted ? "Unmute" : "Mute"}
            </button>
            <button type="button" className="ghost danger" onClick={() => void endCall()} disabled={!live && !running}>
              <PhoneOff size={16} /> End
            </button>
          </div>
          {guidance || (mode === "live" && liveReason) ? <p className="guidance">{guidance || liveReason}</p> : null}
        </section>

        <section className="card quality" aria-label="Live transcript and quality">
          <div className="quality-head">
            <h2>Live transcript</h2>
            <dl className="counters">
              <Counter label="Leaked words" value={counters.leaked} />
              <Counter label="False barge-ins" value={counters.bargeIns} />
              <Counter label="Clipped words" value={counters.clipped} />
              <Counter label="Turns" value={counters.turns} />
            </dl>
          </div>
          <Transcript turns={turns} />
        </section>
      </div>

      <section className="card compare" aria-label="Route comparison">
        <h2>Route comparison</h2>
        <table>
          <thead>
            <tr>
              <th>Route</th>
              <th>VAD hears</th>
              <th>STT hears</th>
              <th>Short answers</th>
            </tr>
          </thead>
          <tbody>
            {config.routes.map((item) => (
              <tr key={item.route} className={item.route === route ? "selected" : ""}>
                <td>{item.title}</td>
                <td>{item.vad_hears}</td>
                <td>{item.stt_hears}</td>
                <td>{item.short_answers}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function RouteButton({
  id,
  title,
  note,
  selected,
  onSelect,
}: {
  id: RouteId;
  title: string;
  note: string;
  selected: RouteId;
  onSelect: (id: RouteId) => void;
}) {
  return (
    <button type="button" className={selected === id ? "option on" : "option"} aria-pressed={selected === id} onClick={() => onSelect(id)}>
      <strong>{title}</strong>
      <span>{note}</span>
    </button>
  );
}

function PipelineButton({
  id,
  title,
  note,
  selected,
  onSelect,
}: {
  id: PipelineId;
  title: string;
  note: string;
  selected: PipelineId;
  onSelect: (id: PipelineId) => void;
}) {
  return (
    <button type="button" className={selected === id ? "option on" : "option"} aria-pressed={selected === id} onClick={() => onSelect(id)}>
      <strong>{title}</strong>
      <span>{note}</span>
    </button>
  );
}

function Counter({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function labelState(state: CallState): string {
  if (state === "connecting") return "Connecting";
  if (state === "listening") return "Listening";
  if (state === "speaking") return "Speaking";
  if (state === "extracting") return "Extracting notes";
  if (state === "saved") return "Saved";
  if (state === "error") return "Needs attention";
  return "Idle";
}

function formatTime(total: number): string {
  const minutes = Math.floor(total / 60).toString().padStart(2, "0");
  const seconds = (total % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

function liveBlocker(config: StudioConfig, route: RouteId): string {
  if (!config.openai_configured) {
    return "Live calls need OPENAI_API_KEY. Demo mode runs with no keys.";
  }
  if (route === "raw") return "";
  const cloud = config.krisp_backend === "cloud" && config.krisp_cloud_configured;
  const viva = config.krisp_backend === "viva" && config.krisp_viva_configured;
  if (cloud || viva) return "";
  return "This route needs KRISP_BACKEND=cloud with KRISP_API_KEY, or viva with a model path. Demo mode still simulates it.";
}
