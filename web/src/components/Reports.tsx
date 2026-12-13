import { Copy, Download, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { copyText } from "../api";
import type { FeedbackRecord, FeedbackStats } from "../types";
import { Transcript } from "./Transcript";

const emptyStats: FeedbackStats = {
  total_calls: 0,
  average_csat: 0,
  positive_sentiment_pct: 0,
  barge_ins_prevented: 0,
};

export function Reports({
  records,
  stats,
  selectedId,
  onSelect,
  onOpenStudio,
  notify,
  query,
  onQuery,
}: {
  records: FeedbackRecord[];
  stats: FeedbackStats | null;
  selectedId: string;
  onSelect: (id: string) => void;
  onOpenStudio: () => void;
  notify: (message: string) => void;
  query: { route: string; pipeline: string; sentiment: string; q: string };
  onQuery: (next: { route: string; pipeline: string; sentiment: string; q: string }) => void;
}) {
  const [draft, setDraft] = useState(query.q);
  const totals = stats ?? emptyStats;
  const selected = useMemo(
    () => records.find((record) => record.session_id === selectedId) ?? records[0],
    [records, selectedId],
  );

  if (totals.total_calls === 0 && records.length === 0 && !query.q && !query.route) {
    return (
      <section className="empty-state">
        <p className="eyebrow">Reports</p>
        <h1>No feedback calls yet</h1>
        <p>Run a $0 demo call. The report keeps the transcript and the score. The audio is not stored.</p>
        <button type="button" className="primary" onClick={onOpenStudio}>
          Run a call
        </button>
      </section>
    );
  }

  return (
    <div className="workspace">
      <header className="page-head">
        <div>
          <p className="eyebrow">Reports</p>
          <h1>Feedback dashboard</h1>
        </div>
      </header>
      <section className="kpis" aria-label="Saved session totals">
        <Kpi label="Total feedback calls" value={String(totals.total_calls)} />
        <Kpi label="Average CSAT" value={totals.average_csat.toFixed(1)} />
        <Kpi label="Positive sentiment" value={`${totals.positive_sentiment_pct.toFixed(0)}%`} />
        <Kpi label="False barge-ins prevented" value={String(totals.barge_ins_prevented)} />
      </section>
      <form
        className="filters"
        onSubmit={(event) => {
          event.preventDefault();
          onQuery({ ...query, q: draft });
        }}
      >
        <label className="search">
          <Search size={16} />
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Search summary or transcript"
            aria-label="Search feedback"
          />
        </label>
        <select aria-label="Filter by isolation route" value={query.route} onChange={(event) => onQuery({ ...query, route: event.target.value })}>
          <option value="">All routes</option>
          <option value="krisp_split_path">Krisp Split Path</option>
          <option value="krisp_isolation">Krisp Isolation</option>
          <option value="raw">Raw Audio</option>
        </select>
        <select aria-label="Filter by pipeline" value={query.pipeline} onChange={(event) => onQuery({ ...query, pipeline: event.target.value })}>
          <option value="">All pipelines</option>
          <option value="modular">STT + LLM + TTS</option>
          <option value="realtime">Realtime</option>
        </select>
        <select aria-label="Filter by sentiment" value={query.sentiment} onChange={(event) => onQuery({ ...query, sentiment: event.target.value })}>
          <option value="">All sentiments</option>
          <option value="positive">Positive</option>
          <option value="mixed">Mixed</option>
          <option value="neutral">Neutral</option>
          <option value="negative">Negative</option>
        </select>
        <button type="submit" className="ghost">Search</button>
      </form>
      <div className="split">
        <ul className="session-list" aria-label="Saved sessions">
          {records.length === 0 ? <li className="muted">No sessions match those filters.</li> : null}
          {records.map((record) => (
            <li key={record.session_id}>
              <button
                type="button"
                className={selected?.session_id === record.session_id ? "on" : ""}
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
        {selected ? (
          <article className="card detail">
            <header className="detail-head">
              <div>
                <p className="eyebrow">
                  {selected.source} · {labelRoute(selected.route_mode)} · {labelPipeline(selected.pipeline_mode)}
                </p>
                <h2>{selected.product_area}</h2>
                <span className={`tag tag-${selected.sentiment === "negative" ? "rose" : selected.sentiment === "positive" ? "emerald" : "amber"}`}>
                  {selected.sentiment}
                </span>
              </div>
              <p className="score" aria-label="CSAT score">{selected.csat_score}/5</p>
            </header>
            <h3>Executive summary</h3>
            <p className="summary">{selected.summary}</p>
            <div className="three">
              <Block title="Highlights" items={selected.highlights} />
              <Block title="Pain points" items={selected.pain_points} />
              <Block title="Action items" items={selected.action_items} />
            </div>
            <p className="muted">
              Follow-up {selected.follow_up_permitted ? "allowed" : "not requested"}. Isolation latency{" "}
              {selected.telemetry.isolation_latency_ms.toFixed(1)} ms. Leaked words {selected.telemetry.leaked_background_words}.
              False barge-ins {selected.telemetry.false_barge_ins}. Clipped words {selected.telemetry.clipped_words}.
              {selected.telemetry.failover_to_raw ? ` Krisp failed over to raw (${selected.telemetry.failover_reason}).` : ""}
            </p>
            <div className="row-actions">
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  void copyText(selected.summary).then(() => notify("Summary copied"));
                }}
              >
                <Copy size={16} /> Copy summary
              </button>
              <a className="ghost" href={`/api/feedback/${selected.session_id}/export.md`} onClick={() => notify("Markdown download started")}>
                <Download size={16} /> Download Markdown
              </a>
              <a className="ghost" href={`/api/feedback/${selected.session_id}/export.json`} onClick={() => notify("JSON download started")}>
                <Download size={16} /> Download JSON
              </a>
            </div>
            <h3>Transcript</h3>
            <Transcript turns={selected.transcript} />
          </article>
        ) : null}
      </div>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <article className="card kpi">
      <p>{label}</p>
      <strong>{value}</strong>
    </article>
  );
}

function Block({ title, items }: { title: string; items: string[] }) {
  return (
    <section>
      <h3>{title}</h3>
      {items.length === 0 ? <p className="muted">None</p> : <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>}
    </section>
  );
}

function labelRoute(route: string): string {
  if (route === "krisp_isolation") return "Krisp Isolation";
  if (route === "krisp_split_path") return "Krisp Split Path";
  return "Raw Audio";
}

function labelPipeline(pipeline: string): string {
  return pipeline === "realtime" ? "Realtime" : "STT + LLM + TTS";
}
