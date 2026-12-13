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
  const [showTranscript, setShowTranscript] = useState(true);
  const totals = stats ?? emptyStats;
  const selected = useMemo(
    () => records.find((record) => record.session_id === selectedId) ?? records[0],
    [records, selectedId],
  );

  if (totals.total_calls === 0 && records.length === 0 && !query.q && !query.route && !query.pipeline && !query.sentiment) {
    return (
      <section className="empty-state">
        <p className="eyebrow">Feedback Reports</p>
        <h1>No sessions yet</h1>
        <p className="muted">Run a $0 demo. The report keeps the transcript and the score. The audio is not stored.</p>
        <button type="button" className="primary" onClick={onOpenStudio}>New session</button>
      </section>
    );
  }

  return (
    <div className="workspace">
      <header className="page-head">
        <div>
          <p className="eyebrow">Feedback Reports</p>
          <h1>Executive view</h1>
        </div>
      </header>
      <section className="kpis" aria-label="Saved session totals">
        <Kpi label="Total sessions" value={String(totals.total_calls)} />
        <Kpi label="Average CSAT" value={totals.average_csat.toFixed(1)} />
        <Kpi label="Positive sentiment" value={`${totals.positive_sentiment_pct.toFixed(0)}%`} />
        <Kpi label="Background noise blocked" value={String(totals.barge_ins_prevented)} />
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
          <input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Search summary or transcript" aria-label="Search feedback" />
        </label>
        <select aria-label="Filter by sentiment" value={query.sentiment} onChange={(event) => onQuery({ ...query, sentiment: event.target.value })}>
          <option value="">All sentiments</option>
          <option value="positive">Positive</option>
          <option value="mixed">Mixed</option>
          <option value="neutral">Neutral</option>
          <option value="negative">Negative</option>
        </select>
        <select aria-label="Filter by isolation route" value={query.route} onChange={(event) => onQuery({ ...query, route: event.target.value })}>
          <option value="">All routes</option>
          <option value="krisp_split_path">Krisp Split Path</option>
          <option value="krisp_isolation">Krisp Isolation</option>
          <option value="raw">Raw mic</option>
        </select>
        <select aria-label="Filter by pipeline" value={query.pipeline} onChange={(event) => onQuery({ ...query, pipeline: event.target.value })}>
          <option value="">All pipelines</option>
          <option value="modular">Modular STT→LLM→TTS</option>
          <option value="realtime">OpenAI Realtime</option>
        </select>
        <button type="submit" className="ghost">Search</button>
      </form>
      <div className="split">
        <ul className="session-list" aria-label="Saved sessions">
          {records.length === 0 ? <li className="muted">No sessions match those filters.</li> : null}
          {records.map((record) => (
            <li key={record.session_id}>
              <button type="button" className={selected?.session_id === record.session_id ? "on" : ""} onClick={() => onSelect(record.session_id)}>
                <strong className="num">{record.csat_score}/5 · {record.sentiment}</strong>
                <span>{record.product_area} · {labelRoute(record.route_mode)} · {record.session_id.slice(0, 8)}</span>
              </button>
            </li>
          ))}
        </ul>
        {selected ? (
          <article className="panel detail">
            <header className="page-head">
              <div>
                <p className="eyebrow">{selected.source} · {labelRoute(selected.route_mode)} · {labelPipeline(selected.pipeline_mode)}</p>
                <h2>{selected.product_area}</h2>
                <em className={`tag ${selected.sentiment === "negative" ? "tag-danger" : selected.sentiment === "positive" ? "tag-ok" : "tag-warn"}`}>{selected.sentiment}</em>
              </div>
              <p className="score num" aria-label="CSAT score">{selected.csat_score}/5</p>
            </header>
            <h3>Executive summary</h3>
            <p className="summary">{selected.summary}</p>
            <div className="three">
              <Block title="Verbatim highlights" items={selected.highlights} />
              <Block title="Pain points" items={selected.pain_points} />
              <Block title="Follow-up actions" items={selected.action_items} />
            </div>
            <p className="muted">
              Follow-up {selected.follow_up_permitted ? "allowed" : "not requested"}. Isolation latency{" "}
              <span className="num">{selected.telemetry.isolation_latency_ms.toFixed(1)} ms</span>. Leaked words {selected.telemetry.leaked_background_words}.
              False barge-ins {selected.telemetry.false_barge_ins}. Clipped words {selected.telemetry.clipped_words}.
              {selected.telemetry.failover_to_raw ? ` Krisp failed over to raw (${selected.telemetry.failover_reason}).` : ""}
            </p>
            <div className="row-actions">
              <button type="button" className="ghost" onClick={() => { void copyText(selected.summary).then(() => notify("Summary copied")); }}>
                <Copy size={16} /> Copy Markdown
              </button>
              <a className="ghost" href={`/api/feedback/${selected.session_id}/export.md`} onClick={() => notify("Markdown download started")}>
                <Download size={16} /> Download Markdown
              </a>
              <a className="ghost" href={`/api/feedback/${selected.session_id}/export.json`} onClick={() => notify("JSON download started")}>
                <Download size={16} /> Download JSON
              </a>
              <button type="button" className="ghost" onClick={() => setShowTranscript((open) => !open)}>
                {showTranscript ? "Hide transcript" : "Show transcript"}
              </button>
            </div>
            {showTranscript ? <Transcript turns={selected.transcript} /> : null}
          </article>
        ) : null}
      </div>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <article className="kpi">
      <p>{label}</p>
      <strong className="num">{value}</strong>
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
  return "Raw mic";
}

function labelPipeline(pipeline: string): string {
  return pipeline === "realtime" ? "OpenAI Realtime" : "Modular STT→LLM→TTS";
}
