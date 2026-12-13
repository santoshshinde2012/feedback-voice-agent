import { Copy, Download, MessageSquare, Search, Shield, Smile, Star } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { copyText } from "../api";
import type { FeedbackRecord, FeedbackStats } from "../types";
import { Transcript } from "./Transcript";
import { Widget } from "./Widget";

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
  const [showTranscript, setShowTranscript] = useState(false);
  const totals = stats ?? emptyStats;
  const selected = useMemo(
    () => records.find((record) => record.session_id === selectedId) ?? records[0],
    [records, selectedId],
  );

  if (totals.total_calls === 0 && records.length === 0 && !query.q && !query.route && !query.pipeline && !query.sentiment) {
    return (
      <div className="bento">
        <Widget className="span-12" title="Feedback Reports" subtitle="No sessions yet">
          <p className="muted">Run a $0 demo. The report keeps the transcript and the score. The audio is not stored.</p>
          <button type="button" className="primary" onClick={onOpenStudio}>New session</button>
        </Widget>
      </div>
    );
  }

  return (
    <div className="bento">
      <Kpi title="Total Sessions" value={String(totals.total_calls)} hint="Saved calls" icon={<MessageSquare size={16} />} />
      <Kpi title="Average CSAT" value={totals.average_csat.toFixed(1)} hint="Mean score, 1 to 5" icon={<Star size={16} />} />
      <Kpi title="Positive Sentiment" value={`${totals.positive_sentiment_pct.toFixed(0)}%`} hint="Share of positive notes" icon={<Smile size={16} />} />
      <Kpi title="Noise Blocked" value={String(totals.barge_ins_prevented)} hint="Prevented barge-ins" icon={<Shield size={16} />} />

      <Widget className="span-12 toolbar" bare>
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
            <option value="raw">Raw Mic</option>
          </select>
          <select aria-label="Filter by pipeline" value={query.pipeline} onChange={(event) => onQuery({ ...query, pipeline: event.target.value })}>
            <option value="">All pipelines</option>
            <option value="modular">Modular STT→LLM→TTS</option>
            <option value="realtime">OpenAI Realtime</option>
          </select>
          <button type="submit" className="ghost">Search</button>
          <button type="button" className="ghost" onClick={() => { setDraft(""); onQuery({ route: "", pipeline: "", sentiment: "", q: "" }); }}>Reset</button>
          <a className="ghost" href={csvHref(query)} onClick={() => notify("CSV download started")}>
            <Download size={14} /> Export CSV
          </a>
        </form>
      </Widget>

      <Widget className="span-4 row-detail" title="Sessions" subtitle={`${records.length} shown`} bodyClassName="scroll-body">
        <ul className="session-list" aria-label="Saved sessions">
          {records.length === 0 ? <li className="muted">No sessions match those filters.</li> : null}
          {records.map((record) => (
            <li key={record.session_id}>
              <button type="button" className={selected?.session_id === record.session_id ? "on" : ""} onClick={() => onSelect(record.session_id)}>
                <span className="row-top">
                  <strong>{record.product_area}</strong>
                  <em className="tag tag-info num">{record.csat_score}/5</em>
                </span>
                <span className="row-meta">
                  <em className="tag">{labelRoute(record.route_mode)}</em>
                  <span className="mono">{record.session_id.slice(0, 8)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Widget>

      <Widget
        className="span-8 row-detail"
        title={selected ? selected.product_area : "Report"}
        subtitle={selected ? `${selected.source} · ${labelRoute(selected.route_mode)}` : "Select a session"}
        actions={selected ? (
          <>
            <span className="tag tag-info num">{selected.csat_score}/5</span>
            <button type="button" className="ghost" onClick={() => { void copyText(reportMarkdown(selected)).then(() => notify("Markdown copied")); }}>
              <Copy size={14} /> Copy MD
            </button>
            <a className="ghost" href={`/api/feedback/${selected.session_id}/export.md`} onClick={() => notify("Markdown download started")}>
              <Download size={14} /> MD
            </a>
            <a className="ghost" href={`/api/feedback/${selected.session_id}/export.json`} onClick={() => notify("JSON download started")}>
              <Download size={14} /> JSON
            </a>
          </>
        ) : null}
        bodyClassName="scroll-body"
      >
        {selected ? (
          <>
            <h3>Executive summary</h3>
            <p className="summary">{selected.summary}</p>
            <div className="pair">
              <Block title="Pain points" items={selected.pain_points} />
              <Block title="Follow-up actions" items={selected.action_items} />
            </div>
            <h3>Verbatim highlights</h3>
            <ul>{selected.highlights.map((item) => <li key={item}>{item}</li>)}</ul>
            <p className="muted">
              Follow-up {selected.follow_up_permitted ? "allowed" : "not requested"}. Latency{" "}
              <span className="num">{selected.telemetry.isolation_latency_ms.toFixed(1)} ms</span>.
              Leaked {selected.telemetry.leaked_background_words}. Barge-ins {selected.telemetry.false_barge_ins}. Clipped {selected.telemetry.clipped_words}.
            </p>
            <button type="button" className="ghost" onClick={() => setShowTranscript((open) => !open)}>
              {showTranscript ? "Hide transcript" : "Show transcript"}
            </button>
            {showTranscript ? <Transcript turns={selected.transcript} /> : null}
          </>
        ) : <p className="muted">Choose a session from the list.</p>}
      </Widget>
    </div>
  );
}

function Kpi({ title, value, hint, icon }: { title: string; value: string; hint: string; icon: ReactNode }) {
  return (
    <Widget className="span-3 kpi-widget" title={title} actions={<span className="icon-badge" aria-hidden="true">{icon}</span>}>
      <p className="kpi-num num">{value}</p>
      <p className="muted">{hint}</p>
    </Widget>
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

function reportMarkdown(record: FeedbackRecord): string {
  const pains = record.pain_points.map((item) => `- ${item}`).join("\n");
  const actions = record.action_items.map((item) => `- ${item}`).join("\n");
  return `# ${record.product_area}\n\n${record.summary}\n\n## Pain points\n${pains}\n\n## Follow-up actions\n${actions}\n`;
}

function csvHref(query: { route: string; pipeline: string; sentiment: string; q: string }): string {
  const params = new URLSearchParams();
  if (query.route) params.set("route", query.route);
  if (query.pipeline) params.set("pipeline", query.pipeline);
  if (query.sentiment) params.set("sentiment", query.sentiment);
  if (query.q) params.set("q", query.q);
  const text = params.toString();
  return text ? `/api/sessions/export.csv?${text}` : "/api/sessions/export.csv";
}

function labelRoute(route: string): string {
  if (route === "krisp_isolation") return "Krisp Isolation";
  if (route === "krisp_split_path") return "Krisp Split Path";
  return "Raw Mic";
}
