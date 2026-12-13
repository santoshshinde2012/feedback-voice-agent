import type { PipelineId, RouteId, StudioConfig } from "../types";

const LAYERS = [
  ["api", "HTTP and WebRTC signaling. Checks loopback, then calls a use case."],
  ["application", "Demo, live, query, and export use cases. They only see ports."],
  ["ports", "AudioIsolator, VoicePipelineStrategy, FeedbackExtractor, reader, writer, publisher."],
  ["adapters", "Raw, Krisp Cloud, Krisp VIVA, scripted demo, OpenAI, SQLite, Pipecat runner."],
  ["domain", "Feedback records, routes, and hearing rules. No framework imports."],
];

export function Architecture({
  config,
  route,
  pipeline,
}: {
  config: StudioConfig;
  route: RouteId;
  pipeline: PipelineId;
}) {
  const stages = config.plans[pipeline] ?? [];
  const selected = config.routes.find((item) => item.route === route);
  return (
    <div className="architecture">
      <section>
        <h2>Active wiring</h2>
        <p>
          Route <strong>{selected?.title ?? route}</strong>. VAD hears {selected?.vad_hears}. STT hears{" "}
          {selected?.stt_hears}. Pipeline <strong>{pipeline === "realtime" ? "Realtime API" : "STT + LLM + TTS"}</strong>.
          Krisp backend <strong>{config.krisp_backend}</strong>.
        </p>
        <ol className="stages">
          {stages.map((stage) => (
            <li key={stage}>{stage}</li>
          ))}
        </ol>
      </section>
      <section>
        <h2>SOLID layers</h2>
        <ol className="layers">
          {LAYERS.map(([name, copy]) => (
            <li key={name}>
              <strong>{name}</strong>
              <span>{copy}</span>
            </li>
          ))}
        </ol>
      </section>
      <section>
        <h2>Budget</h2>
        <table>
          <thead>
            <tr>
              <th>Path</th>
              <th>What you pay</th>
              <th>Rough 3-minute call</th>
            </tr>
          </thead>
          <tbody>
            {config.budget.map((row) => (
              <tr key={row.path}>
                <td>{row.path}</td>
                <td>{row.pay}</td>
                <td>{row.estimate}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="hint">Audio from a call is not written to disk. Reports keep text and scores.</p>
      </section>
    </div>
  );
}
