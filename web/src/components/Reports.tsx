import { ChevronDown, Download, FileText, MessageSquare, Plus, Search, Shield, Smile, Star } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import type { FeedbackRecord, FeedbackStats } from "../types";
import { labelRoute } from "../feedback";
import { AudioMetrics } from "./AudioMetrics";
import { CopyReportButton } from "./CopyReportButton";
import { Transcript } from "./Transcript";
import { Widget } from "./Widget";
import "./Reports.css";

const emptyStats: FeedbackStats = {
  total_calls: 0,
  average_csat: 0,
  positive_sentiment_pct: 0,
  barge_ins_prevented: 0,
};

export function Reports({
  records,
  loading = false,
  failed = false,
  stats,
  selectedId,
  onSelect,
  onOpenStudio,
  notify,
  query,
  onQuery,
}: {
  records: FeedbackRecord[];
  loading?: boolean;
  failed?: boolean;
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

  if (!loading && !failed && totals.total_calls === 0 && records.length === 0 && !query.q && !query.route && !query.pipeline && !query.sentiment) {
    return (
      <Widget className="reports-empty" bare>
        <div className="empty-copy">
          <FileText size={28} />
          <h2>No sessions yet</h2>
          <p>Start a call or run a $0 demo to see the transcript, score and notes here.</p>
          <button type="button" className="primary" onClick={onOpenStudio}><Plus size={16} /> New session</button>
        </div>
      </Widget>
    );
  }

  return (
    <div className="reports-grid">
      <div className="kpis">
        <Kpi title="Total Sessions" value={String(totals.total_calls)} hint="Saved calls" icon={<MessageSquare size={16} />} />
        <Kpi title="Average CSAT" value={totals.average_csat.toFixed(1)} hint="Mean score, 1 to 5" icon={<Star size={16} />} />
        <Kpi title="Positive Sentiment" value={`${totals.positive_sentiment_pct.toFixed(0)}%`} hint="Share of positive notes" icon={<Smile size={16} />} />
        <Kpi title="Noise Blocked" value={String(totals.barge_ins_prevented)} hint="Prevented barge-ins in demos" icon={<Shield size={16} />} />
      </div>

      <Widget className="reports-toolbar" bare>
        <form
          className="filters"
          onSubmit={(event) => {
            event.preventDefault();
            onQuery({ ...query, q: draft });
          }}
        >
          <label className="search">
            <Search size={16} />
            <input maxLength={80} value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Search reports" aria-label="Search feedback" />
          </label>
          <div className="filter-fields">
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
              <option value="modular">Modular</option>
              <option value="realtime">OpenAI Realtime</option>
            </select>
          </div>
          <button type="submit" className="primary">Search</button>
          <button type="button" className="ghost" onClick={() => { setDraft(""); onQuery({ route: "", pipeline: "", sentiment: "", q: "" }); }}>Reset</button>
          <a className="ghost" href={csvHref(query)} onClick={() => notify("CSV download started")}>
            <Download size={14} /> Export CSV
          </a>
        </form>
      </Widget>

      <Widget className="sessions" title="Sessions" icon={<MessageSquare size={18} />} actions={<span className="tag">{records.length} shown</span>}>
        <ul className="session-list" aria-label="Saved sessions" aria-busy={loading}>
          {records.length === 0 && (
            <li className="muted">{loading ? "Loading reports…" : failed ? "Reports unavailable." : "No sessions match those filters."}</li>
          )}
          {records.map((record) => (
            <li key={record.session_id}>
              <button type="button" aria-pressed={selected?.session_id === record.session_id} className={selected?.session_id === record.session_id ? "on" : ""} onClick={() => onSelect(record.session_id)}>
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
        className="report-detail"
        title={selected ? selected.product_area : "Report"}
        subtitle={selected ? `${selected.source === "live" ? "Live" : "Demo"} · ${labelRoute(selected.route_mode)}` : "Select a session"}
        actions={selected ? (
          <>
            <span className="tag tag-info num">{selected.csat_score}/5</span>
            <CopyReportButton report={selected} notify={notify} label="Copy MD" />
            <a className="ghost" href={`/api/feedback/${selected.session_id}/export.md`} onClick={() => notify("Markdown download started")}>
              <Download size={14} /> MD
            </a>
            <a className="ghost" href={`/api/feedback/${selected.session_id}/export.json`} onClick={() => notify("JSON download started")}>
              <Download size={14} /> JSON
            </a>
          </>
        ) : null}
        bodyClassName="prose"
      >
        {selected ? (
          <>
            <h3>Executive summary</h3>
            <p className="summary">{selected.summary}</p>
            <div className="pair">
              <Block title="Pain points" items={selected.pain_points} />
              <Block title="Follow-up actions" items={selected.action_items} />
            </div>
            {selected.highlights.length > 0 && <Block title="Verbatim highlights" items={selected.highlights} />}
            <div className="report-meta">
              <span>Sentiment <strong>{selected.sentiment}</strong></span>
              <span>Follow-up <strong>{selected.follow_up_permitted ? "Allowed" : "Not requested"}</strong></span>
            </div>
            <AudioMetrics
              leaked={selected.telemetry.leaked_background_words}
              bargeIns={selected.telemetry.false_barge_ins}
              clipped={selected.telemetry.clipped_words}
              latency={selected.telemetry.isolation_latency_ms}
              latencyBasis={selected.telemetry.isolation_latency_basis}
            />
            <button type="button" className="disclosure" aria-expanded={showTranscript} onClick={() => setShowTranscript((open) => !open)}>
              {showTranscript ? "Hide transcript" : "Show transcript"} <ChevronDown size={16} />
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
    <Widget className="kpi-widget" title={title} actions={<span className="icon-badge" aria-hidden="true">{icon}</span>}>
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

function csvHref(query: { route: string; pipeline: string; sentiment: string; q: string }): string {
  const params = new URLSearchParams();
  if (query.route) params.set("route", query.route);
  if (query.pipeline) params.set("pipeline", query.pipeline);
  if (query.sentiment) params.set("sentiment", query.sentiment);
  if (query.q) params.set("q", query.q);
  const text = params.toString();
  return text ? `/api/sessions/export.csv?${text}` : "/api/sessions/export.csv";
}
