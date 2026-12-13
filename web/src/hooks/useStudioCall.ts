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

function aborted(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

export function useStudioCall({
  config,
  route,
  pipeline,
  onSaved,
  notify,
}: {
  config: StudioConfig;
  route: RouteId;
  pipeline: PipelineId;
  onSaved: (record: FeedbackRecord) => void;
  notify: (message: string) => void;
}) {
  const manualMode = useRef(false);
  const [mode, setModeState] = useState<"demo" | "live">(() => preferredCallMode(config, route));
  const [state, setState] = useState<CallState>("idle");
  const [turns, setTurns] = useState<TranscriptTurn[]>([]);
  const [receivedAt, setReceivedAt] = useState<Record<number, string>>({});
  const [counters, setCounters] = useState(idleCounters);
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [live, setLive] = useState<LiveCall | null>(null);
  const [guidance, setGuidance] = useState("");
  const [report, setReport] = useState<FeedbackRecord | null>(null);
  const [scenario, setScenario] = useState<ScenarioId>("noisy_cafe");
  const abortRef = useRef<AbortController | null>(null);
  const liveSessionRef = useRef("");
  const liveReason = liveBlocker(config, route);
  const running =
    state === "connecting" || state === "listening" || state === "speaking" || state === "extracting";

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    if (manualMode.current) return;
    setModeState(preferredCallMode(config, route));
  }, [config, route]);

  function setMode(next: "demo" | "live") {
    manualMode.current = true;
    setModeState(next);
  }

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

  async function runDemo(nextScenario?: ScenarioId) {
    const chosenScenario = nextScenario ?? scenario;
    if (nextScenario) setScenario(nextScenario);
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setGuidance("");
    setTurns([]);
    setReceivedAt({});
    setReport(null);
    setCounters(idleCounters);
    setSeconds(0);
    setState("connecting");
    try {
      const { sessionId } = await startDemo(
        { route, pipeline, paceMs: config.demo_pace_ms, scenarioId: chosenScenario },
        controller.signal,
      );
      setState("listening");
      let failed = false;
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
            setCounters(countersFrom(telemetry));
          }
          if (event.kind === "error") {
            failed = true;
            setState("error");
            setGuidance(String(event.payload.message ?? "The demo call failed."));
          }
        },
        controller.signal,
      );
      if (controller.signal.aborted || failed) return;
      setState("extracting");
      const saved = await fetchRecord(sessionId, controller.signal);
      if (controller.signal.aborted) return;
      setReport(saved);
      onSaved(saved);
      setState("saved");
      notify("Report saved");
    } catch (error) {
      if (aborted(error) || controller.signal.aborted) return;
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
      liveSessionRef.current = opened.sessionId;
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
      liveSessionRef.current = "";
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
    const sessionId = liveSessionRef.current;
    if (live) {
      await live.disconnect();
      setLive(null);
    }
    if (!sessionId) {
      setState("saved");
      notify("Call ended");
      return;
    }
    setState("extracting");
    try {
      const saved = await fetchSessionWhenSaved(sessionId);
      setReport(saved);
      setCounters(countersFrom(saved.telemetry));
      onSaved(saved);
      setState("saved");
      notify("Report saved");
    } catch {
      setState("saved");
      notify("Call ended");
    } finally {
      liveSessionRef.current = "";
    }
  }

  function toggleMute() {
    const next = !muted;
    setMuted(next);
    live?.setMicEnabled(!next);
    if (mode === "demo") notify("The demo call does not use your microphone.");
  }

  return {
    mode,
    setMode,
    state,
    turns,
    receivedAt,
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

function countersFrom(telemetry: Telemetry) {
  return {
    leaked: telemetry.leaked_background_words,
    bargeIns: telemetry.false_barge_ins,
    clipped: telemetry.clipped_words,
    turns: telemetry.caller_turns + telemetry.agent_turns + telemetry.bystander_turns,
    latency: telemetry.isolation_latency_ms,
    latencyBasis: telemetry.isolation_latency_basis ?? "",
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
  return "This route needs KRISP_BACKEND=cloud with KRISP_API_KEY, or viva with a model path. The demo still simulates it.";
}
