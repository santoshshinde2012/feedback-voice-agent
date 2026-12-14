import { countersFrom } from "../feedback";
import { useEffect, useRef, useState } from "react";
import { fetchRecord, fetchSessionWhenSaved, openLiveSession, startDemo, streamSession } from "../api/client";
import { startLiveCall, type LiveCall } from "../api/live";
import type {
  CallState,
  FeedbackRecord,
  PipelineId,
  RouteId,
  ScenarioId,
  StudioConfig,
  Telemetry,
  TranscriptTurn,
} from "../types";

const idleCounters = { leaked: 0, bargeIns: 0, clipped: 0, turns: 0, latency: 0, latencyBasis: "" };
const noTimestamps: Record<number, string> = {};

export function useStudioCall({
  config,
  initialMode,
  route,
  pipeline,
  onSaved,
  notify,
}: {
  config: StudioConfig;
  initialMode?: "demo" | "live";
  route: RouteId;
  pipeline: PipelineId;
  onSaved: (record: FeedbackRecord) => void;
  notify: (message: string) => void;
}) {
  // Pick an initial mode once. Changing the route must never turn a demo into a paid call.
  const [mode, setModeState] = useState<"demo" | "live">(() => initialMode ?? preferredCallMode(config, route));
  const [state, setState] = useState<CallState>("idle");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [receivedAt, setReceivedAt] = useState<Record<number, string>>({});
  const [counters, setCounters] = useState(idleCounters);
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [live, setLive] = useState<(LiveCall & { sessionId: string }) | null>(null);
  const [guidance, setGuidance] = useState("");
  const [report, setReport] = useState<FeedbackRecord | null>(null);
  const [scenario, setScenario] = useState<ScenarioId>("noisy_cafe");
  const abortRef = useRef<AbortController | null>(null);
  const finishing = useRef<AbortSignal | null>(null);
  const nextTurn = useRef(0);
  const liveReason = liveBlocker(config, route);
  const active = state === "listening" || state === "speaking";
  const running = active || state === "connecting" || state === "extracting";

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  function setMode(next: "demo" | "live") {
    if (running || next === mode) return;
    setModeState(next);
    setGuidance("");
    if (state === "error") setState("idle");
  }

  useEffect(() => {
    if (!active) return;
    const started = performance.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((performance.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [active]);

  function stamp(turn: TranscriptTurn) {
    const at = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setReceivedAt((current) => ({ ...current, [turn.turn_index]: at }));
    setTurns((current) => [...current, turn]);
  }

  function beginCall() {
    abortRef.current?.abort();
    abortRef.current = new AbortController();
    finishing.current = null;
    nextTurn.current = 0;
    setLive(null);
    setMuted(false);
    setGuidance("");
    setTurns([]);
    setReceivedAt({});
    setReport(null);
    setCounters(idleCounters);
    setSeconds(0);
    setState("connecting");
    return abortRef.current.signal;
  }

  function showReport(saved: FeedbackRecord) {
    setReport(saved);
    setCounters(countersFrom(saved.telemetry));
    onSaved(saved);
    setState("saved");
    notify("Report saved");
  }

  async function runDemo(nextScenario?: ScenarioId) {
    const chosenScenario = nextScenario ?? scenario;
    if (nextScenario) {
      setScenario(nextScenario);
      setMode("demo");
    }
    const signal = beginCall();
    try {
      const { sessionId } = await startDemo(
        { route, pipeline, paceMs: config.demo_pace_ms, scenarioId: chosenScenario },
        signal,
      );
      if (signal.aborted) return;
      setState("listening");
      let failed = false;
      await streamSession(
        sessionId,
        (event) => {
          if (signal.aborted) return;
          if (event.kind === "turn") {
            const turn = event.payload.turn as TranscriptTurn;
            stamp(turn);
            setState(turn.role === "agent" ? "speaking" : "listening");
          }
          if (event.kind === "telemetry") {
            const telemetry = event.payload as unknown as Telemetry;
            setCounters(countersFrom(telemetry));
          }
          if (event.kind === "error") {
            failed = true;
            setState("error");
            setGuidance(String(event.payload.message ?? "The demo call failed."));
          }
        },
        signal,
      );
      if (signal.aborted || failed) return;
      setState("extracting");
      const saved = await fetchRecord(sessionId, signal);
      if (signal.aborted) return;
      showReport(saved);
    } catch (error) {
      if (signal.aborted) return;
      setState("error");
      setGuidance(error instanceof Error ? error.message : "The demo call failed.");
    }
  }

  async function runLive() {
    if (liveReason) {
      setGuidance(liveReason);
      return;
    }
    const signal = beginCall();
    try {
      const { sessionId } = await openLiveSession({ route, pipeline }, signal);
      if (signal.aborted) return;
      const call = await startLiveCall({
        sessionId,
        route,
        pipeline,
        onState: (next) => {
          if (signal.aborted) return;
          if (next === "connected") setState("listening");
          if (next === "disconnected") void finishLive(sessionId, signal);
          if (next === "error") setGuidance("The live connection encountered an error.");
        },
        onUserText: (text) => pushLive("caller", text),
        onBotText: (text) => pushLive("agent", text),
      }, signal);
      if (signal.aborted || finishing.current === signal) return;
      setLive({ ...call, sessionId });
      setState("listening");
    } catch (error) {
      if (signal.aborted) return;
      setState("error");
      const message = error instanceof Error ? error.message : "The live call did not start.";
      setGuidance(
        /permission|notallowed/i.test(message)
          ? "The browser blocked the microphone. Allow microphone access and try again."
          : message,
      );
    }
  }

  function pushLive(role: TranscriptTurn["role"], text: string) {
    stamp({
      turn_index: nextTurn.current++,
      role,
      text,
      leaked_background: [],
      clipped_words: [],
      false_barge_in: false,
      clipped: false,
      route,
      pipeline_mode: pipeline,
    });
    setCounters((current) => ({ ...current, turns: current.turns + 1 }));
    setState(role === "agent" ? "speaking" : "listening");
  }

  async function finishLive(sessionId: string, signal: AbortSignal, call?: LiveCall) {
    // An End click and a peer disconnect can arrive before React commits the next render.
    if (signal.aborted || finishing.current === signal) return;
    finishing.current = signal;
    setLive(null);
    setMuted(false);
    setState("extracting");
    try {
      await call?.disconnect();
      if (signal.aborted) return;
      const saved = await fetchSessionWhenSaved(sessionId, signal);
      if (signal.aborted) return;
      setGuidance("");
      showReport(saved);
    } catch {
      if (signal.aborted) return;
      setState("error");
      setGuidance("Unable to confirm the report was saved. Check Feedback Reports shortly.");
    }
  }

  async function endCall() {
    const controller = abortRef.current;
    if (!controller || state === "extracting") return;
    if (live) {
      await finishLive(live.sessionId, controller.signal, live);
      return;
    }
    controller.abort();
    setState("idle");
    setGuidance("");
    notify(mode === "demo" ? "Playback stopped. The demo report may still be saved." : "Connection canceled");
  }

  function toggleMute() {
    if (!live) return;
    const next = !muted;
    live.setMicEnabled(!next);
    setMuted(next);
  }

  // Browser callbacks can split or miss a turn. Never attach their times to different saved text.
  const transcript = report?.transcript ?? turns;
  const keepTimes = report?.source !== "live" || transcript.every(
    (turn, index) => turn.role === turns[index]?.role && turn.text === turns[index]?.text,
  );

  return {
    mode,
    setMode,
    state,
    turns: transcript,
    receivedAt: keepTimes ? receivedAt : noTimestamps,
    counters,
    seconds,
    muted,
    live,
    guidance,
    report,
    scenario,
    liveReason,
    running,
    runDemo,
    runLive,
    endCall,
    toggleMute,
  };
}

export function preferredCallMode(config: StudioConfig, route: RouteId): "demo" | "live" {
  if (!config.live_ready || liveBlocker(config, route)) return "demo";
  return "live";
}

function liveBlocker(config: StudioConfig, route: RouteId): string {
  if (!config.openai_configured) {
    return "Live calls need OPENAI_API_KEY. The $0 demo runs with no keys.";
  }
  if (route === "raw") return "";
  const cloud = config.krisp_backend === "cloud" && config.krisp_cloud_configured;
  const viva = config.krisp_backend === "viva" && config.krisp_viva_configured;
  if (cloud || viva) return "";
  return "Choose Raw Mic for a live call without Krisp, or configure Krisp Cloud or local VIVA for this route.";
}
