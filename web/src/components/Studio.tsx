import { Mic, MicOff, Phone, PhoneOff, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { openLiveSession, startDemo, streamSession } from "../api";
import { startLiveCall, type LiveCall } from "../live/call";
import type {
  CallState,
  FeedbackRecord,
  PipelineId,
  RouteId,
  StudioConfig,
  Telemetry,
  TranscriptTurn,
} from "../types";
import { Transcript } from "./Transcript";

const idleCounters = { leaked: 0, bargeIns: 0, clipped: 0, turns: 0, latency: 0 };

const SCENARIOS: { title: string; detail: string; route: RouteId }[] = [
  {
    title: "Noisy café bug report",
    detail: "Same feedback call on the raw mic. Background voices can barge in.",
    route: "raw",
  },
  {
    title: "Open-office feature request",
    detail: "Krisp Isolation cleans both listeners. A short answer can be clipped.",
    route: "krisp_isolation",
  },
  {
    title: "Quiet checkout praise",
    detail: "Krisp Split Path keeps short answers and blocks false barge-ins.",
    route: "krisp_split_path",
  },
];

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
  const [receivedAt, setReceivedAt] = useState<Record<number, string>>({});
  const [counters, setCounters] = useState(idleCounters);
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [live, setLive] = useState<LiveCall | null>(null);
  const [guidance, setGuidance] = useState("");
  const [report, setReport] = useState<FeedbackRecord | null>(null);
  const liveReason = liveBlocker(config, route);
  const running = state === "connecting" || state === "listening" || state === "speaking" || state === "extracting";

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  function stamp(turn: TranscriptTurn) {
    const at = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setReceivedAt((current) => ({ ...current, [turn.turn_index]: at }));
    setTurns((current) => [...current, turn]);
  }

  async function runDemo(nextRoute?: RouteId) {
    const chosen = nextRoute ?? route;
    if (nextRoute) onRoute(nextRoute);
    setGuidance("");
    setTurns([]);
    setReceivedAt({});
    setReport(null);
    setCounters(idleCounters);
    setSeconds(0);
    setState("connecting");
    const controller = new AbortController();
    try {
      const { sessionId } = await startDemo({ route: chosen, pipeline, paceMs: config.demo_pace_ms });
      setState("listening");
      await streamSession(
        sessionId,
        (event) => {
          if (event.kind === "turn") {
            const turn = event.payload.turn as TranscriptTurn;
            stamp(turn);
            setState(turn.role === "agent" ? "speaking" : "listening");
          }
          if (event.kind === "telemetry") {
            const telemetry = event.payload as unknown as Telemetry;
            setCounters({
              leaked: telemetry.leaked_background_words,
              bargeIns: telemetry.false_barge_ins,
              clipped: telemetry.clipped_words,
              turns: telemetry.caller_turns + telemetry.agent_turns + telemetry.bystander_turns,
              latency: telemetry.isolation_latency_ms,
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
      setReport(saved);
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
    setReceivedAt({});
    setReport(null);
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
      setGuidance(
        message.includes("Permission") || message.includes("NotAllowed")
          ? "The browser blocked the microphone. Allow microphone access and try again."
          : message,
      );
    }
  }

  function pushLive(role: TranscriptTurn["role"], text: string) {
    const at = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setTurns((current) => {
      const turn: TranscriptTurn = {
        turn_index: current.length,
        role,
        text,
        leaked_background: [],
        clipped_words: [],
        false_barge_in: false,
        clipped: false,
        route,
        pipeline_mode: pipeline,
      };
      setReceivedAt((times) => ({ ...times, [turn.turn_index]: at }));
      return [...current, turn];
    });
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
          <p className="eyebrow">Voice Studio</p>
          <h1>Hear the caller. Keep the notes.</h1>
        </div>
        <div className="pills" role="group" aria-label="Call mode">
          <button type="button" className={mode === "demo" ? "on" : ""} onClick={() => setMode("demo")}>$0 Demo</button>
          <button type="button" className={mode === "live" ? "on" : ""} onClick={() => setMode("live")}>Live mic</button>
        </div>
      </header>

      <div className="pills" aria-label="Session setup">
        <div className="field">
          <span>Pipeline</span>
          <div className="pills" role="group" aria-label="OpenAI pipeline">
            <button type="button" className={pipeline === "modular" ? "on" : ""} onClick={() => onPipeline("modular")}>Modular STT→LLM→TTS</button>
            <button type="button" className={pipeline === "realtime" ? "on" : ""} onClick={() => onPipeline("realtime")}>OpenAI Realtime</button>
          </div>
        </div>
        <div className="field">
          <span>Audio isolation</span>
          <div className="pills" role="group" aria-label="Isolation route">
            <button type="button" className={route === "krisp_split_path" ? "on" : ""} aria-pressed={route === "krisp_split_path"} onClick={() => onRoute("krisp_split_path")}>Krisp Split Path</button>
            <button type="button" className={route === "krisp_isolation" ? "on" : ""} aria-pressed={route === "krisp_isolation"} onClick={() => onRoute("krisp_isolation")}>Krisp Isolation</button>
            <button type="button" className={route === "raw" ? "on" : ""} aria-pressed={route === "raw"} onClick={() => onRoute("raw")}>Raw mic</button>
          </div>
        </div>
      </div>

      <section className="hero" aria-label="Call stage">
        <div className={running ? "orb-wrap live" : "orb-wrap"} aria-hidden="true">
          <div className="orb">
            <Sparkles size={28} />
            <div className="wave">{Array.from({ length: 9 }, (_, index) => <i key={index} style={{ animationDelay: `${index * 0.08}s` }} />)}</div>
          </div>
        </div>
        <p className="state-badge" role="status" aria-live="polite">{labelState(state)}</p>
        <p className="timer" aria-label="Call timer">{formatTime(seconds)}</p>
        <div className="hero-actions">
          {mode === "demo" ? (
            <button type="button" className="primary" disabled={running} onClick={() => void runDemo()}>
              <Phone size={16} /> Run $0 Demo Call
            </button>
          ) : (
            <button type="button" className="primary" disabled={running || liveReason !== ""} onClick={() => void runLive()}>
              <Phone size={16} /> Start Live Call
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

      <section className="suggestions" aria-label="Guided demo scenarios">
        {SCENARIOS.map((item) => (
          <button key={item.route} type="button" className="suggestion" disabled={running} onClick={() => void runDemo(item.route)}>
            <strong>{item.title}</strong>
            <span>{item.detail}</span>
          </button>
        ))}
      </section>

      <div className="live-grid">
        <section className="panel" aria-label="Live transcript">
          <h2>Transcript</h2>
          <Transcript turns={turns} receivedAt={receivedAt} />
        </section>
        <section className="panel" aria-label="Structured feedback">
          <h2>Feedback intelligence</h2>
          <div className="intel-top">
            <div className="csat" style={{ ["--p" as string]: String(((report?.csat_score ?? 0) / 5) * 100) }} aria-label="CSAT score">
              <span className="num">{report ? `${report.csat_score}/5` : "—"}</span>
            </div>
            <div>
              {report ? <em className="tag tag-info">{report.sentiment}</em> : <p className="muted">Run a session to score the call.</p>}
              <p>{report?.product_area ?? "Product area appears after the notes are extracted."}</p>
            </div>
          </div>
          {report ? (
            <>
              <h3>Key themes</h3>
              <ul>{report.highlights.map((item) => <li key={item}>{item}</li>)}</ul>
              <h3>Action items</h3>
              <ul>{report.action_items.map((item) => <li key={item}>{item}</li>)}</ul>
            </>
          ) : null}
          <dl className="metrics">
            <div><dt>Leaked background words</dt><dd className="num">{counters.leaked}</dd></div>
            <div><dt>False barge-ins</dt><dd className="num">{counters.bargeIns}</dd></div>
            <div><dt>Clipped words</dt><dd className="num">{counters.clipped}</dd></div>
            <div><dt>Isolation latency</dt><dd className="num latency">{counters.latency.toFixed(1)} ms</dd></div>
          </dl>
        </section>
      </div>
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
    return "Live calls need OPENAI_API_KEY. The $0 demo runs with no keys.";
  }
  if (route === "raw") return "";
  const cloud = config.krisp_backend === "cloud" && config.krisp_cloud_configured;
  const viva = config.krisp_backend === "viva" && config.krisp_viva_configured;
  if (cloud || viva) return "";
  return "This route needs KRISP_BACKEND=cloud with KRISP_API_KEY, or viva with a model path. The demo still simulates it.";
}
