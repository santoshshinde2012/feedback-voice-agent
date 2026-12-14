import { Activity, AudioLines, FileText, MessagesSquare, Mic, MicOff, Phone, PhoneOff, Play, Smile } from "lucide-react";
import { labelRoute } from "../feedback";
import { AudioMetrics } from "./AudioMetrics";
import { CopyReportButton } from "./CopyReportButton";
import { useStudioCall } from "../hooks/useStudioCall";
import type { CallState, FeedbackRecord, PipelineId, RouteId, ScenarioId, StudioConfig } from "../types";
import { Transcript } from "./Transcript";
import { Widget } from "./Widget";
import "./Studio.css";

const WAVE_HEIGHTS = [3, 6, 11, 6, 14, 23, 10, 17, 31, 50, 29, 14, 24, 39, 19, 10, 18, 8, 12, 5];

const SCENARIOS: { id: ScenarioId; title: string }[] = [
  { id: "noisy_cafe", title: "Noisy Café" },
  { id: "open_office", title: "Open Office" },
  { id: "quiet_checkout", title: "Quiet Checkout" },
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
  const {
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
  } = useStudioCall({ config, route, pipeline, onSaved, notify });

  const wave = (
    <span className="wave">
      {WAVE_HEIGHTS.map((height, i) => <i key={i} style={{ height, animationDelay: `-${i * 0.13}s` }} />)}
    </span>
  );

  return (
    <div className="studio-grid">
      <Widget className="studio-toolbar" bare>
        <div className="seg-group">
          <span>Pipeline</span>
          <div className="seg" role="group" aria-label="OpenAI pipeline">
            <button type="button" disabled={running} className={pipeline === "modular" ? "on" : ""} aria-pressed={pipeline === "modular"} title="Modular STT → LLM → TTS" onClick={() => onPipeline("modular")}>Modular<span className="pipeline-stages"> STT → LLM → TTS</span></button>
            <button type="button" disabled={running} className={pipeline === "realtime" ? "on" : ""} aria-pressed={pipeline === "realtime"} onClick={() => onPipeline("realtime")}>OpenAI Realtime</button>
          </div>
        </div>
        <div className="seg-group">
          <span>Audio route</span>
          <div className="seg" role="group" aria-label="Isolation route">
            <button type="button" disabled={running} className={route === "krisp_split_path" ? "on" : ""} aria-pressed={route === "krisp_split_path"} onClick={() => onRoute("krisp_split_path")}>Krisp Split Path</button>
            <button type="button" disabled={running} className={route === "krisp_isolation" ? "on" : ""} aria-pressed={route === "krisp_isolation"} onClick={() => onRoute("krisp_isolation")}>Krisp Isolation</button>
            <button type="button" disabled={running} className={route === "raw" ? "on" : ""} aria-pressed={route === "raw"} onClick={() => onRoute("raw")}>Raw Mic</button>
          </div>
        </div>
        <div className="seg-group">
          <span>Input mode</span>
          <div className="seg" role="group" aria-label="Call mode">
            <button type="button" disabled={running} className={mode === "demo" ? "on" : ""} aria-pressed={mode === "demo"} onClick={() => setMode("demo")}>$0 Demo</button>
            <button type="button" disabled={running} className={mode === "live" ? "on" : ""} aria-pressed={mode === "live"} onClick={() => setMode("live")}>Live Mic</button>
          </div>
        </div>
      </Widget>

      <Widget
        className="voice-session"
        icon={<AudioLines size={18} />}
        title="Voice Session"
        actions={<span className={`tag state-badge state-${state}`} role="status" aria-live="polite">{labelState(state)}</span>}
      >
        <div className="stage-body">
          <div className={running ? "visualizer live" : "visualizer"} aria-hidden="true">
            {wave}
            <span className="orb">{muted ? <MicOff size={30} /> : <Mic size={30} />}</span>
            {wave}
          </div>
          <p className="timer mono" aria-label="Call timer">{formatTime(seconds)}</p>
          <div className="call-actions">
            {mode === "demo" ? (
              <button type="button" className="primary" disabled={running} onClick={() => void runDemo()}>
                <Phone size={16} /> Run $0 Demo Call
              </button>
            ) : (
              <button type="button" className="primary" disabled={running || liveReason !== ""} onClick={() => void runLive()}>
                <Phone size={16} /> Start Live Call
              </button>
            )}
            <button type="button" className="ghost" aria-label={muted ? "Unmute" : "Mute"} title={muted ? "Unmute" : "Mute"} onClick={toggleMute} aria-pressed={muted} disabled={!live}>
              {muted ? <MicOff size={16} /> : <Mic size={16} />} <span>{muted ? "Unmute" : "Mute"}</span>
            </button>
            <button type="button" className="ghost danger" aria-label="End" title="End call" onClick={() => void endCall()} disabled={!running || state === "extracting"}>
              <PhoneOff size={16} /> <span>End</span>
            </button>
          </div>
          {guidance || (mode === "live" && liveReason) ? <p className="guidance">{guidance || liveReason}</p> : null}
        </div>
        {mode === "demo" && (
          <div className="chip-row" role="group" aria-label="Guided demo scenarios">
            {SCENARIOS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={scenario === item.id ? "chip on" : "chip"}
                aria-pressed={scenario === item.id}
                disabled={running}
                onClick={() => void runDemo(item.id)}
              >
                <Play size={12} /> {item.title}
              </button>
            ))}
          </div>
        )}
      </Widget>

      <Widget
        className="live-transcript"
        icon={<MessagesSquare size={18} />}
        title="Live Transcript"
        actions={<>
          <span className="tag">{counters.turns} {counters.turns === 1 ? "turn" : "turns"}</span>
          <span className="tag tag-info route">{labelRoute(route)}</span>
        </>}
        bodyClassName="scroll-body"
      >
        <Transcript turns={turns} receivedAt={receivedAt} />
      </Widget>

      <Widget className="sentiment" title="Sentiment & CSAT" icon={<Smile size={18} />}>
        <div className="csat" style={{ background: `conic-gradient(var(--blue) ${(report?.csat_score ?? 0) * 20}%, var(--divider) 0)` }} aria-label="CSAT score">
          <span>{report ? `${report.csat_score}/5` : "—"}</span>
        </div>
        <dl className="score-details">
          <div><dt>Sentiment</dt><dd>{report?.sentiment ?? "—"}</dd></div>
          <div><dt>Product area</dt><dd>{report?.product_area ?? "—"}</dd></div>
          <div><dt>Follow-up</dt><dd>{report ? (report.follow_up_permitted ? "Allowed" : "Not requested") : "—"}</dd></div>
        </dl>
      </Widget>

      <Widget
        className="notes"
        title="Structured notes"
        icon={<FileText size={18} />}
        actions={<CopyReportButton report={report} notify={notify} label="Copy" />}
      >
        {report ? (
          <div className="prose">
            <p>{report.summary}</p>
            <h3>Pain points</h3>
            <ul>{report.pain_points.slice(0, 2).map((item) => <li key={item}>{item}</li>)}</ul>
            <h3>Follow-up actions</h3>
            <ul>{report.action_items.slice(0, 2).map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        ) : (
          <div className="empty-copy">
            <FileText size={24} />
            <p>Your summary and follow-up actions will appear after the call.</p>
          </div>
        )}
      </Widget>

      <Widget className="telemetry" title="Krisp audio telemetry" icon={<Activity size={18} />}>
        <AudioMetrics {...counters} />
      </Widget>
    </div>
  );
}

function labelState(state: CallState): string {
  if (state === "connecting") return "Connecting";
  if (state === "listening") return "Listening";
  if (state === "speaking") return "Active";
  if (state === "extracting") return "Saving";
  if (state === "saved") return "Saved";
  if (state === "error") return "Needs attention";
  return "Idle";
}

function formatTime(total: number): string {
  const minutes = Math.floor(total / 60).toString().padStart(2, "0");
  const seconds = (total % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

