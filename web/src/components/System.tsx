import type { PipelineId, RouteId, StudioConfig } from "../types";
import { Widget } from "./Widget";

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
    <div className="bento">
      <Widget className="span-6" title="Provider readiness" subtitle="Booleans only. No secrets.">
        <ul className="check-list">
          {checks.map(([label, ready, detail]) => (
            <li key={label}>
              <em className={ready ? "tag tag-ok" : "tag tag-warn"}>{ready ? "Ready" : "Not configured"}</em>
              <div>
                <strong>{label}</strong>
                <p className="muted">{detail}</p>
              </div>
            </li>
          ))}
        </ul>
      </Widget>
      <Widget className="span-6" title="Call cost and privacy" subtitle="Rough 3-minute estimates">
        <ul className="check-list">
          {(config.budget.length > 0 ? config.budget : FALLBACK_BUDGET).map((row) => (
            <li key={row.path}>
              <strong>{row.path}</strong>
              <span className="num">{row.estimate}</span>
            </li>
          ))}
        </ul>
        <p className="muted card-copy">Audio from a call is not written to disk.</p>
        <p className="muted card-copy">
          Active route {selected?.title ?? route}. Pipeline {pipeline === "realtime" ? "OpenAI Realtime" : "Modular STT→LLM→TTS"}.
        </p>
      </Widget>
      <Widget className="span-12" title="SOLID architecture layers" subtitle="Dependency direction points inward">
        <ol className="layers">
          {LAYERS.map(([name, copy], index) => (
            <li key={name}>
              <strong className="mono">{index + 1}. {name}</strong>
              <span>{copy}</span>
            </li>
          ))}
        </ol>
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
