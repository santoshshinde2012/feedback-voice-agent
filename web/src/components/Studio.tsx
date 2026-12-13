import { Copy, Mic, MicOff, Phone, PhoneOff, Sparkles } from "lucide-react";
import { copyText } from "../api";
import { useStudioCall } from "../hooks/useStudioCall";
import type { CallState, FeedbackRecord, PipelineId, RouteId, ScenarioId, StudioConfig } from "../types";
import { Transcript } from "./Transcript";
import { Widget } from "./Widget";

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

  const routeLabel = route === "raw" ? "Raw Mic" : route === "krisp_isolation" ? "Krisp Isolation" : "Krisp Split Path";

  return (
    <div className="bento">
      <Widget className="span-12 toolbar" bare>
        <div className="seg-group">
          <span>Pipeline</span>
          <div className="seg" role="group" aria-label="OpenAI pipeline">
            <button type="button" className={pipeline === "modular" ? "on" : ""} aria-pressed={pipeline === "modular"} onClick={() => onPipeline("modular")}>Modular STT→LLM→TTS</button>
            <button type="button" className={pipeline === "realtime" ? "on" : ""} aria-pressed={pipeline === "realtime"} onClick={() => onPipeline("realtime")}>OpenAI Realtime</button>
          </div>
        </div>
        <div className="seg-group">
          <span>Audio route</span>
          <div className="seg" role="group" aria-label="Isolation route">
            <button type="button" className={route === "krisp_split_path" ? "on" : ""} aria-pressed={route === "krisp_split_path"} onClick={() => onRoute("krisp_split_path")}>Krisp Split Path</button>
            <button type="button" className={route === "krisp_isolation" ? "on" : ""} aria-pressed={route === "krisp_isolation"} onClick={() => onRoute("krisp_isolation")}>Krisp Isolation</button>
            <button type="button" className={route === "raw" ? "on" : ""} aria-pressed={route === "raw"} onClick={() => onRoute("raw")}>Raw Mic</button>
          </div>
        </div>
        <div className="seg-group">
          <span>Input mode</span>
          <div className="seg" role="group" aria-label="Call mode">
            <button type="button" className={mode === "demo" ? "on" : ""} aria-pressed={mode === "demo"} onClick={() => setMode("demo")}>$0 Demo</button>
            <button type="button" className={mode === "live" ? "on" : ""} aria-pressed={mode === "live"} onClick={() => setMode("live")}>Live Mic</button>
          </div>
        </div>
      </Widget>

      <Widget
        className="span-5 row-stage"
        title="Voice Session"
        actions={<span className="state-badge" role="status" aria-live="polite">{labelState(state)}</span>}
      >
        <div className="stage-body">
          <div className={running ? "orb-wrap live" : "orb-wrap"} aria-hidden="true">
            <div className="orb">
              <Sparkles size={26} />
              <div className="wave">{Array.from({ length: 9 }, (_, index) => <i key={index} style={{ animationDelay: `${index * 0.08}s` }} />)}</div>
            </div>
          </div>
          <p className="timer mono" aria-label="Call timer">{formatTime(seconds)}</p>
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
        </div>
        <div className="chip-row" aria-label="Guided demo scenarios">
          {SCENARIOS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={scenario === item.id ? "chip on" : "chip"}
              aria-pressed={scenario === item.id}
              disabled={running}
              onClick={() => void runDemo(item.id)}
            >
              {item.title}
            </button>
          ))}
        </div>
      </Widget>

      <Widget
        className="span-7 row-stage"
        title="Live Transcript"
        actions={<><span className="tag tag-info">{counters.turns} turns</span><span className="tag tag-ok">{routeLabel}</span></>}
        bodyClassName="scroll-body"
      >
        <Transcript turns={turns} receivedAt={receivedAt} />
      </Widget>

      <Widget className="span-4" title="Sentiment & CSAT" bodyClassName="center-body">
        <div className="intel-top">
          <div className="csat" style={{ ["--p" as string]: String(((report?.csat_score ?? 0) / 5) * 100) }} aria-label="CSAT score">
            <span className="num">{report ? `${report.csat_score}/5` : "—"}</span>
          </div>
          <div>
            {report ? <em className="tag tag-info">{report.sentiment}</em> : <p className="muted">No score yet</p>}
            <p>{report?.product_area ?? "Product area"}</p>
            <p className="muted">{report ? (report.follow_up_permitted ? "Follow-up allowed" : "No follow-up") : "Follow-up unknown"}</p>
          </div>
        </div>
      </Widget>

      <Widget
        className="span-4"
        title="Structured notes"
        actions={
          <button
            type="button"
            className="ghost"
            disabled={!report}
            onClick={() => {
              if (!report) return;
              void copyText(notesMarkdown(report)).then(() => notify("Markdown copied"));
            }}
          >
            <Copy size={14} /> Copy Markdown
          </button>
        }
      >
        <p>{report?.summary ?? "The executive summary appears after the call is saved."}</p>
        {report ? (
          <>
            <h3>Pain points</h3>
            <ul>{report.pain_points.slice(0, 2).map((item) => <li key={item}>{item}</li>)}</ul>
            <h3>Follow-up actions</h3>
            <ul>{report.action_items.slice(0, 2).map((item) => <li key={item}>{item}</li>)}</ul>
          </>
        ) : null}
      </Widget>

      <Widget className="span-4" title="Krisp audio telemetry">
        <dl className="metrics tiles">
          <div><dt>Leaked words</dt><dd className="num">{counters.leaked}</dd></div>
          <div><dt>False barge-ins</dt><dd className="num">{counters.bargeIns}</dd></div>
          <div><dt>Clipped words</dt><dd className="num">{counters.clipped}</dd></div>
          <div><dt>{latencyLabel(counters.latencyBasis)}</dt><dd className="num latency">{counters.latency.toFixed(1)} ms</dd></div>
        </dl>
      </Widget>
    </div>
  );
}

function latencyLabel(basis: string): string {
  if (basis === "modeled") return "Modeled latency";
  if (basis === "measured") return "Measured latency";
  return "Isolation latency";
}

function labelState(state: CallState): string {
  if (state === "connecting" || state === "listening") return "Listening";
  if (state === "speaking" || state === "extracting") return "Active";
  if (state === "saved") return "Saved";
  if (state === "error") return "Needs attention";
  return "Idle";
}

function notesMarkdown(report: FeedbackRecord): string {
  const pains = report.pain_points.map((item) => `- ${item}`).join("\n");
  const actions = report.action_items.map((item) => `- ${item}`).join("\n");
  return `# ${report.product_area}\n\n${report.summary}\n\n## Pain points\n${pains}\n\n## Follow-up actions\n${actions}\n`;
}

function formatTime(total: number): string {
  const minutes = Math.floor(total / 60).toString().padStart(2, "0");
  const seconds = (total % 60).toString().padStart(2, "0");
  return `${minutes}:${seconds}`;
}

