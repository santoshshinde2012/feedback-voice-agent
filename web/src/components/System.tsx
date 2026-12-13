import type { PipelineId, RouteId, StudioConfig } from "../types";

const LAYERS = [
  ["api", "HTTP, WebRTC signaling, and the request id. No business rules."],
  ["application", "Demo, live, query, and export. They only see ports."],
  ["ports", "Isolator, pipeline, extractor, reader, writer, publisher."],
  ["adapters", "Krisp, OpenAI, SQLite, and the Pipecat runner."],
  ["domain", "Records, routes, and hearing rules. No framework imports."],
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
    ["OpenAI", config.openai_configured],
    ["Krisp Cloud", config.krisp_cloud_configured],
    ["Krisp VIVA", config.krisp_viva_configured],
    ["WebRTC signaling", config.webrtc_ready],
    ["SQLite storage", config.sqlite_ready],
  ] as const;
  return (
    <div className="workspace">
      <header className="page-head">
        <div>
          <p className="eyebrow">System</p>
          <h1>Provider readiness</h1>
        </div>
      </header>
      <section className="readiness" aria-label="Provider readiness">
        {checks.map(([label, ready]) => (
          <article key={label} className="card check">
            <span className={ready ? "dot ok" : "dot"} aria-hidden="true" />
            <div>
              <h2>{label}</h2>
              <p>{ready ? "Ready" : "Not configured"}</p>
            </div>
          </article>
        ))}
      </section>
      <section className="card">
        <h2>Active path</h2>
        <p>
          Route <strong>{selected?.title ?? route}</strong>. VAD hears {selected?.vad_hears}. STT hears {selected?.stt_hears}.
          Pipeline <strong>{pipeline === "realtime" ? "Realtime Speech-to-Speech" : "STT + LLM + TTS"}</strong>.
          Krisp backend <strong>{config.krisp_backend}</strong>.
        </p>
        <ol className="stages">
          {stages.map((stage) => (
            <li key={stage}>{stage}</li>
          ))}
        </ol>
      </section>
      <section className="card">
        <h2>SOLID boundaries</h2>
        <ol className="layers">
          {LAYERS.map(([name, copy]) => (
            <li key={name}>
              <strong>{name}</strong>
              <span>{copy}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
