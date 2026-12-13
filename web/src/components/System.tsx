import type { PipelineId, RouteId, StudioConfig } from "../types";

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
    ["Krisp Local SDK", config.krisp_viva_configured, "On-machine VIVA model"],
    ["SQLite WAL", config.sqlite_ready, "Text reports only"],
    ["Privacy", !config.audio_stored, "No raw audio stored"],
  ] as const;
  return (
    <div className="workspace">
      <header className="page-head">
        <div>
          <p className="eyebrow">System & Architecture</p>
          <h1>Provider readiness</h1>
        </div>
      </header>
      <section className="readiness" aria-label="Provider readiness">
        {checks.map(([label, ready, detail]) => (
          <article key={label} className="check">
            <em className={ready ? "tag tag-ok" : "tag tag-warn"}>{ready ? "Ready" : "Not configured"}</em>
            <div>
              <h2>{label}</h2>
              <p>{detail}</p>
            </div>
          </article>
        ))}
      </section>
      <section className="panel">
        <h2>Active path</h2>
        <p>
          Route <strong>{selected?.title ?? route}</strong>. VAD hears {selected?.vad_hears}. STT hears {selected?.stt_hears}.
          Pipeline <strong>{pipeline === "realtime" ? "OpenAI Realtime" : "Modular STT→LLM→TTS"}</strong>.
          Krisp backend <strong className="mono">{config.krisp_backend}</strong>.
        </p>
        <ol className="stages">
          {stages.map((stage) => <li key={stage} className="mono">{stage}</li>)}
        </ol>
      </section>
      <section className="panel">
        <h2>SOLID architecture map</h2>
        <ol className="layers">
          {LAYERS.map(([name, copy]) => (
            <li key={name}>
              <strong className="mono">{name}</strong>
              <span>{copy}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
