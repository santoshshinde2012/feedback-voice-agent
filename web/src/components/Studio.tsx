import { Activity, ArrowUpRight, AudioLines, FileText, LoaderCircle, MessagesSquare, Mic, MicOff, Phone, PhoneOff, Play, Smile } from "lucide-react";
import { useId, useRef } from "react";
import { labelRoute } from "../feedback";
import { useStudioCall } from "../hooks/useStudioCall";
import type { CallState, FeedbackRecord, PipelineId, RouteId, StudioConfig } from "../types";
import { AudioMetrics } from "./AudioMetrics";
import { CallSettings } from "./CallSettings";
import { CopyReportButton } from "./CopyReportButton";
import { DemoScenarios, RoutePreview, scenarios } from "./SessionPreview";
import { Transcript } from "./Transcript";
import { Widget } from "./Widget";
import "./Studio.css";

const WAVE_HEIGHTS = [4, 9, 16, 8, 13, 28, 14, 10, 27, 43, 22, 36, 62, 43, 24, 32, 18, 45, 32, 16, 23, 10, 15, 6];
const stateLabels: Record<CallState, string> = {
  idle: "Idle",
  connecting: "Connecting",
  listening: "Listening",
  speaking: "Agent speaking",
  extracting: "Saving",
  saved: "Saved",
  error: "Needs attention",
};

type Call = ReturnType<typeof useStudioCall>;

export function Studio({
  config, initialMode, onMode, route, pipeline, onRoute, onPipeline, onSaved, onViewReport, notify,
}: {
  config: StudioConfig;
  initialMode?: "demo" | "live";
  onMode?: (mode: "demo" | "live") => void;
  route: RouteId;
  pipeline: PipelineId;
  onRoute: (route: RouteId) => void;
  onPipeline: (pipeline: PipelineId) => void;
  onSaved: (record: FeedbackRecord) => void;
  onViewReport?: (id: string) => void;
  notify: (message: string) => void;
}) {
  const call = useStudioCall({ config, initialMode, route, pipeline, onSaved, notify });
  const { mode, running, report, turns, receivedAt, counters, runDemo } = call;
  const reviewing = report?.route_mode === route && report.pipeline_mode === pipeline && report.source === mode;
  const partial = call.state === "error" && turns[0]?.route === route && turns[0].pipeline_mode === pipeline;
  const hasSession = running || reviewing || partial;
  const cloud = route !== "raw" && config.krisp_backend === "cloud";
  const stage = useRef<HTMLDivElement>(null);

  return (
    <div className="studio-grid" ref={stage}>
      <CallSettings running={running} mode={mode} route={route} pipeline={pipeline}
        onMode={(next) => { call.setMode(next); onMode?.(next); }} onRoute={onRoute} onPipeline={onPipeline} />
      <VoiceSession call={call} reviewing={reviewing} cloud={cloud} onViewReport={onViewReport} />
      {hasSession ? (
        <Widget
          className="live-transcript"
          icon={<MessagesSquare size={18} />}
          title={running ? "Live transcript" : "Transcript"}
          actions={<>
            <span className="tag">{turns.length} {turns.length === 1 ? "turn" : "turns"}</span>
            <span className="tag tag-info route">{labelRoute(route)}</span>
          </>}
          bodyClassName="scroll-body"
        >
          <Transcript turns={turns} receivedAt={receivedAt} />
        </Widget>
      ) : <RoutePreview route={route} />}
      {reviewing && <Results report={report} notify={notify} />}
      {running && mode === "demo" && (
        <Widget className="telemetry during-call" title="Demo audio metrics" icon={<Activity size={18} />}>
          <AudioMetrics demo={counters} />
        </Widget>
      )}
      {mode === "demo" && <DemoScenarios onPlay={(id) => {
        if (stage.current && stage.current.getBoundingClientRect().top < 0) {
          stage.current.scrollIntoView({ block: "start" });
        }
        void runDemo(id);
      }} disabled={running} />}
    </div>
  );
}

function VoiceSession({ call, reviewing, cloud, onViewReport }: {
  call: Call;
  reviewing: boolean;
  cloud: boolean;
  onViewReport?: (id: string) => void;
}) {
  const { mode, state, muted, live, seconds, running, scenario, guidance, liveReason, report } = call;
  const demo = mode === "demo";
  const active = state === "listening" || state === "speaking";
  const message = guidance || (!demo && liveReason);
  const messageId = useId();
  const wave = (
    <span className="wave">
      {WAVE_HEIGHTS.map((height, i) => <i key={i} style={{ height, animationDelay: "-" + (i * 0.13) + "s" }} />)}
    </span>
  );
  const displayState = state === "saved" && !reviewing ? "idle" : state;
  const elapsed = displayState === "idle" ? 0 : seconds;
  const timer = [Math.floor(elapsed / 60), elapsed % 60].map((part) => String(part).padStart(2, "0")).join(":");
  return (
    <Widget
      className="voice-session"
      icon={<AudioLines size={18} />}
      title="Voice session"
      actions={<span className={"tag state-badge state-" + displayState} role="status">
        {muted ? "Muted" : stateLabels[displayState]}
      </span>}
    >
      <div className="stage-body">
        <div className={active && !muted ? "visualizer live" : "visualizer"} aria-hidden="true">
          {wave}
          <span className="orb">
            {running && !active ? <LoaderCircle size={32} className="spinner" /> : muted ? <MicOff size={32} /> : <Mic size={32} />}
          </span>
          {wave}
        </div>
        <p className="timer mono" role="timer" aria-label="Call timer">{timer}</p>
        <div className="call-actions">
          {running ? (
            <>
              {live && (
                <button type="button" className="ghost" onClick={call.toggleMute} aria-pressed={muted}>
                  {muted ? <MicOff size={17} /> : <Mic size={17} />} {muted ? "Unmute" : "Mute"}
                </button>
              )}
              <button type="button" className="primary end-call" onClick={() => void call.endCall()} disabled={state === "extracting"}>
                <PhoneOff size={17} /> {state === "extracting" ? "Saving…" : "End"}
              </button>
            </>
          ) : (
            <>
              {demo ? (
                <button type="button" className="primary" onClick={() => void call.runDemo()}>
                  <Play size={16} fill="currentColor" /> Run $0 Demo Call
                </button>
              ) : (
                <button type="button" className="primary" disabled={Boolean(liveReason)}
                  aria-describedby={message ? messageId : undefined} onClick={() => void call.runLive()}>
                  <Phone size={16} /> Start Live Call
                </button>
              )}
              {report && onViewReport && (
                <button type="button" className="ghost" onClick={() => onViewReport(report.session_id)}>
                  {reviewing ? "View report" : "Last report"} <ArrowUpRight size={16} />
                </button>
              )}
            </>
          )}
        </div>
        {message ? <p className="guidance" id={messageId} role="alert">{message}</p> : (
          <p className="call-hint">
            {demo ? <>{scenarios[scenario].title} · No microphone needed</> : (
              <>Live audio goes to {cloud ? "OpenAI and Krisp Cloud" : "OpenAI"}. Charges may apply.</>
            )}
          </p>
        )}
      </div>
    </Widget>
  );
}

function Results({ report, notify }: {
  report: FeedbackRecord;
  notify: (message: string) => void;
}) {
  return (
    <>
      <Widget className="sentiment" title="Sentiment & CSAT" icon={<Smile size={18} />}>
        <div className="csat" style={{ background: "conic-gradient(var(--blue) " + report.csat_score * 20 + "%, var(--divider) 0)" }}>
          <span>{report.csat_score}/5</span>
        </div>
        <dl className="score-details">
          <div><dt>Sentiment</dt><dd>{report.sentiment}</dd></div>
          <div><dt>Product area</dt><dd>{report.product_area}</dd></div>
          <div><dt>Follow-up</dt><dd>{report.follow_up_permitted ? "Allowed" : "Not requested"}</dd></div>
        </dl>
      </Widget>
      <Widget className="notes" title="Structured notes" icon={<FileText size={18} />}
        actions={<CopyReportButton report={report} notify={notify} label="Copy" />}>
        <div className="prose" tabIndex={0} role="region" aria-label="Call notes">
          <p>{report.summary}</p>
          {report.pain_points.length > 0 && <>
            <h3>Pain points</h3>
            <ul>{report.pain_points.map((item, index) => <li key={index}>{item}</li>)}</ul>
          </>}
          {report.action_items.length > 0 && <>
            <h3>Follow-up actions</h3>
            <ul>{report.action_items.map((item, index) => <li key={index}>{item}</li>)}</ul>
          </>}
        </div>
      </Widget>
      <Widget className="telemetry" title={report.source === "demo" ? "Demo audio metrics" : "Call metrics"} icon={<Activity size={18} />}>
        <AudioMetrics report={report} />
      </Widget>
    </>
  );
}
