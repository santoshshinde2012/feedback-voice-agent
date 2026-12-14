import { CircleDollarSign, Info, Layers, Server, ShieldCheck, Workflow } from "lucide-react";
import { labelRoute } from "../feedback";
import type { PipelineId, RouteId, StudioConfig } from "../types";
import { Widget } from "./Widget";
import "./System.css";

const LAYERS = [
  ["Domain", "Feedback records, audio rules and search."],
  ["Ports", "Contracts for audio, events and storage."],
  ["Application", "Call sessions, reports and exports."],
  ["Adapters", "Pipecat, OpenAI, Krisp and SQLite."],
  ["API", "Local access, requests and event streams."],
  ["Bootstrap", "Settings and service assembly."],
];

const STAGE_NAMES: Record<string, string> = {
  "transport.input": "Audio input",
  route_audio: "Audio routing",
  stt: "Transcription",
  user_aggregator: "Caller context",
  llm: "Text generation",
  tts: "Speech synthesis",
  realtime: "Realtime model",
  "transport.output": "Audio output",
  assistant_aggregator: "Agent context",
};

export function SystemView({
  config,
  route,
  pipeline,
}: {
  config: StudioConfig;
  route: RouteId;
  pipeline: PipelineId;
}) {
  const selected = config.routes.find((item) => item.route === route);
  const stages = config.plans[pipeline] ?? [];
  const cleaner = route === "raw" ? null : config.krisp_backend;
  const providers = [
    ["OpenAI", "Modular and Realtime calls", config.openai_configured, "Key"],
    [
      "Krisp Cloud",
      cleaner === "cloud" ? "Selected for live isolation" : "Streaming voice isolation",
      config.krisp_cloud_configured,
      "Key",
    ],
    [
      "Krisp VIVA",
      cleaner === "viva" ? "Selected for live isolation" : "Local voice isolation",
      config.krisp_viva_configured,
      "Model path",
    ],
  ] as const;

  return (
    <div className="system-grid">
      <Widget icon={<Server size={18} />} title="Providers & storage" bodyClassName="system-panel">
        <dl className="system-list">
          {providers.map(([name, detail, configured, setting]) => (
            <div key={name}>
              <dt><strong>{name}</strong><span>{detail}</span></dt>
              <dd className={configured ? "tag tag-info" : "tag"}>{setting} {configured ? "set" : "missing"}</dd>
            </div>
          ))}
          <div>
            <dt><strong>SQLite</strong><span>Saved reports and transcripts</span></dt>
            <dd className={config.sqlite_ready ? "tag tag-ok" : "tag tag-danger"}>
              {config.sqlite_ready ? "Ready" : "Unavailable"}
            </dd>
          </div>
        </dl>
        <p className="system-note">
          <Info size={16} />
          This page checks local settings only. Credentials and provider connections remain unverified.
        </p>
      </Widget>

      <Widget icon={<CircleDollarSign size={18} />} title="Estimated call costs" bodyClassName="system-panel">
        {config.budget.length ? (
          <dl className="system-list cost-list">
            {config.budget.map((row) => (
              <div key={row.path}>
                <dt><strong>{row.path}</strong></dt>
                <dd className="num">{row.estimate}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="empty-copy">Cost estimates are unavailable.</p>
        )}
        <p className="system-note">
          <ShieldCheck size={16} />
          {config.audio_stored ? "The app stores call audio." : "The app stores reports without audio."}{" "}
          {cleaner === "cloud" ? "This live route sends audio to OpenAI and Krisp Cloud." : "Live calls send audio to OpenAI."}
        </p>
      </Widget>

      <Widget
        className="system-pipeline"
        icon={<Workflow size={18} />}
        title={pipeline === "realtime" ? "Realtime pipeline" : "Modular pipeline"}
        actions={<span className="tag tag-info">{labelRoute(route)}</span>}
      >
        {stages.length ? (
          <ol className="pipeline-stages-list" aria-label="Pipeline stages">
            {stages.map((stage, index) => (
              <li key={stage}>
                <span aria-hidden="true">{index + 1}</span>
                {STAGE_NAMES[stage] ?? stage}
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">Pipeline stages are unavailable.</p>
        )}
        {selected && (
          <dl className="audio-paths">
            <div><dt>Turn detection</dt><dd>{selected.vad_hears}</dd></div>
            <div><dt>Speech model</dt><dd>{selected.stt_hears}</dd></div>
          </dl>
        )}
      </Widget>

      <Widget className="system-layers" icon={<Layers size={18} />} title="Application layers">
        <dl className="layer-list">
          {LAYERS.map(([name, description]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{description}</dd>
            </div>
          ))}
        </dl>
      </Widget>
    </div>
  );
}
