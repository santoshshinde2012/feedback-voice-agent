import { CircleDollarSign, Layers, Server, ShieldCheck } from "lucide-react";
import type { PipelineId, RouteId, StudioConfig } from "../types";
import { Widget } from "./Widget";
import "./System.css";

const LAYERS = [
  ["domain", "Records, routes, and hearing rules. No framework imports."],
  ["ports", "Isolator, pipeline, extractor, reader, writer, publisher."],
  ["adapters", "Krisp, OpenAI, SQLite, and the Pipecat runner."],
  ["application", "Demo, live, query, and export. They only see ports."],
  ["api", "HTTP, WebRTC signaling, and the request id."],
];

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
  const checks = [
    ["OpenAI Modular", config.openai_configured, "STT, chat, and speech"],
    ["OpenAI Realtime", config.openai_configured, "Speech-to-speech session"],
    ["Krisp Cloud", config.krisp_cloud_configured, "Streaming voice isolation"],
    ["Krisp VIVA", config.krisp_viva_configured, "On-machine SDK"],
    ["SQLite WAL", config.sqlite_ready, "Text reports only"],
    ["Privacy", !config.audio_stored, "No raw audio stored"],
  ] as const;
  return (
    <div className="system-grid">
      <Widget icon={<Server size={18} />} title="Provider readiness">
        <ul className="check-list">
          {checks.map(([label, ready, detail]) => (
            <li key={label}>
              <div>
                <strong>{label}</strong>
                <p className="muted">{detail}</p>
              </div>
              <em className={ready ? "tag tag-ok" : "tag tag-warn"}>{ready ? "Ready" : "Not configured"}</em>
            </li>
          ))}
        </ul>
      </Widget>
      <Widget icon={<CircleDollarSign size={18} />} title="Call cost and privacy">
        <ul className="check-list budget">
          {(config.budget.length > 0 ? config.budget : FALLBACK_BUDGET).map((row) => (
            <li key={row.path}>
              <strong>{row.path}</strong>
              <span className="muted">{row.estimate}</span>
            </li>
          ))}
        </ul>
        <div className="call-info">
          <p><ShieldCheck size={16} /> {config.audio_stored ? "Call audio is stored." : "Call audio is never written to disk."}</p>
          <p>{selected?.title ?? route} · {pipeline === "realtime" ? "OpenAI Realtime" : "Modular STT → LLM → TTS"}</p>
        </div>
      </Widget>
      <Widget className="architecture" icon={<Layers size={18} />} title="SOLID architecture layers">
        <ol className="layers">
          {LAYERS.map(([name, copy], index) => (
            <li key={name}>
              <strong className="mono">{index + 1}. {name}</strong>
              <span>{copy}</span>
            </li>
          ))}
        </ol>
        <h3>{pipeline === "realtime" ? "Realtime" : "Modular"} pipeline</h3>
        <ol className="stages">
          {stages.map((stage) => <li key={stage} className="mono">{stage}</li>)}
        </ol>
      </Widget>
    </div>
  );
}

const FALLBACK_BUDGET = [
  { path: "$0 demo", pay: "Nothing", estimate: "$0" },
  { path: "OpenAI modular", pay: "STT, chat, speech", estimate: "$0.03–$0.08" },
];
