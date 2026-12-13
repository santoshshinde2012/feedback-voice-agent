import type { FeedbackRecord } from "../types";
import { Transcript } from "./Transcript";

export function Reports({
  records,
  selectedId,
  onSelect,
}: {
  records: FeedbackRecord[];
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const selected = records.find((record) => record.session_id === selectedId) ?? records[0];
  if (!selected) {
    return (
      <section className="reports empty-page">
        <h2>No reports yet</h2>
        <p>Run a $0 demo call. The report is text only. The microphone audio is not saved.</p>
      </section>
    );
  }
  return (
    <div className="reports">
      <aside>
        <h2>Saved sessions</h2>
        <ul>
          {records.map((record) => (
            <li key={record.session_id}>
              <button
                type="button"
                className={record.session_id === selected.session_id ? "selected" : ""}
                onClick={() => onSelect(record.session_id)}
              >
                <strong>
                  {record.csat_score}/5 · {record.sentiment}
                </strong>
                <span>
                  {record.product_area} · {labelRoute(record.route_mode)} · {record.session_id.slice(0, 8)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <article>
        <header className="report-head">
          <div>
            <p className="eyebrow">
              {selected.source} · {labelRoute(selected.route_mode)} · {labelPipeline(selected.pipeline_mode)}
            </p>
            <h2>{selected.product_area}</h2>
          </div>
          <p className="score">{selected.csat_score}/5</p>
        </header>
        <p className="summary">{selected.summary}</p>
        <div className="columns">
          <Block title="Highlights" items={selected.highlights} />
          <Block title="Pain points" items={selected.pain_points} />
          <Block title="Action items" items={selected.action_items} />
        </div>
        <p className="hint">
          Follow-up {selected.follow_up_permitted ? "allowed" : "not requested"}. Isolation latency{" "}
          {selected.telemetry.isolation_latency_ms.toFixed(1)} ms. Leaked words{" "}
          {selected.telemetry.leaked_background_words}. False barge-ins {selected.telemetry.false_barge_ins}.
          Clipped words {selected.telemetry.clipped_words}.
        </p>
        <div className="actions">
          <a href={`/api/feedback/${selected.session_id}/export.md`}>Download Markdown</a>
          <a href={`/api/feedback/${selected.session_id}/export.json`}>Download JSON</a>
        </div>
        <h3>Transcript</h3>
        <Transcript turns={selected.transcript} />
      </article>
    </div>
  );
}

function Block({ title, items }: { title: string; items: string[] }) {
  return (
    <section>
      <h3>{title}</h3>
      {items.length === 0 ? <p className="empty">None</p> : <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>}
    </section>
  );
}

function labelRoute(route: string): string {
  if (route === "krisp_isolation") return "Krisp Isolation";
  if (route === "krisp_split_path") return "Krisp Split Path";
  return "Raw";
}

function labelPipeline(pipeline: string): string {
  return pipeline === "realtime" ? "Realtime API" : "STT + LLM + TTS";
}
