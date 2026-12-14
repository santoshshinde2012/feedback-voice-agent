import { Check, ChevronDown, Download, FileText, MessageSquare, Plus, Search, Shield, SlidersHorizontal, Smile, Star } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { ReportQuery } from "../hooks/useWorkspace";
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

const sessionDate = new Intl.DateTimeFormat(undefined, {
  day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
});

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
  query: ReportQuery;
  onQuery: (next: ReportQuery) => void;
}) {
  const totals = stats ?? emptyStats;
  const selected = records.find((record) => record.session_id === selectedId) ?? records[0];
  const groupName = useId();
  const filtered = Boolean(query.q || query.route || query.pipeline || query.sentiment);

  if (!loading && !failed && !filtered && !selected && totals.total_calls === 0) {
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
      <div className="kpis" role="group" aria-label="All saved sessions">
        <Kpi title="Total Sessions" value={String(totals.total_calls)} hint="All saved calls" icon={<MessageSquare size={16} />} />
        <Kpi title="Average CSAT" value={totals.average_csat.toFixed(1)} hint="Mean score, 1 to 5" icon={<Star size={16} />} />
        <Kpi title="Positive Sentiment" value={`${totals.positive_sentiment_pct.toFixed(0)}%`} hint="Share of positive notes" icon={<Smile size={16} />} />
        <Kpi title="Noise Blocked" value={String(totals.barge_ins_prevented)} hint="Prevented barge-ins in demos" icon={<Shield size={16} />} />
      </div>

      <ReportFilters query={query} onQuery={onQuery} canExport={Boolean(selected) && !loading && !failed} />
      {selected ? (
        <>
          <Widget className="sessions" title="Sessions" icon={<MessageSquare size={18} />}
            actions={<span className="tag" role="status">{records.length} shown</span>}>
            <div className="session-list" role="radiogroup" aria-label="Saved sessions">
              {records.map((record) => (
                <SessionRow key={record.session_id} record={record} group={groupName}
                  checked={selected.session_id === record.session_id} onSelect={onSelect} />
              ))}
            </div>
          </Widget>
          <ReportDetail key={selected.session_id} selected={selected} notify={notify} />
        </>
      ) : (
        <Widget className="reports-empty reports-message" bare>
          <div className="empty-copy" role="status">
            <Search size={24} />
            <h2>{loading ? "Loading reports…" : failed ? "Reports unavailable" : "No matching sessions"}</h2>
            {!loading && <p>{failed ? "Use Retry above to refresh your reports." : "Try a different keyword or reset the filters."}</p>}
          </div>
        </Widget>
      )}
    </div>
  );
}

function ReportFilters({ query, onQuery, canExport }: {
  query: ReportQuery;
  onQuery: (next: ReportQuery) => void;
  canExport: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState(query.q);
  const filterId = useId();
  const activeCount = [query.route, query.pipeline, query.sentiment].filter(Boolean).length;
  const [expanded, setExpanded] = useState(activeCount > 0);
  useEffect(() => setDraft(query.q), [query.q]);
  const keyword = draft.trim();
  const pending = keyword !== query.q;

  function apply(filters: Partial<ReportQuery>) {
    onQuery({ ...query, q: keyword, ...filters });
  }

  function reset() {
    setDraft("");
    setExpanded(false);
    onQuery({ route: "", pipeline: "", sentiment: "", q: "" });
    input.current?.focus();
  }

  return (
    <Widget className="reports-toolbar" bare>
      <form className="filters" role="search" aria-label="Filter reports" onSubmit={(event) => {
        event.preventDefault();
        apply({});
      }}>
        <div className="report-search">
          <label className="search">
            <Search size={16} />
            <input ref={input} type="search" maxLength={80} value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
                if (!event.target.value && query.q) apply({ q: "" });
              }}
              placeholder="Search reports" aria-label="Search feedback" />
          </label>
          <button type="submit" className="primary">Search</button>
        </div>
        <button type="button" className="ghost filter-toggle" aria-controls={filterId} aria-expanded={expanded}
          onClick={() => setExpanded((open) => !open)}>
          <SlidersHorizontal size={14} /> Filters{activeCount > 0 ? ` (${activeCount})` : ""}
        </button>
        <div className="filter-fields" id={filterId}>
          <select aria-label="Filter by sentiment" value={query.sentiment} onChange={(event) => apply({ sentiment: event.target.value })}>
            <option value="">All sentiments</option>
            <option value="positive">Positive</option>
            <option value="mixed">Mixed</option>
            <option value="neutral">Neutral</option>
            <option value="negative">Negative</option>
          </select>
          <select aria-label="Filter by isolation route" value={query.route} onChange={(event) => apply({ route: event.target.value })}>
            <option value="">All routes</option>
            <option value="krisp_split_path">Krisp Split Path</option>
            <option value="krisp_isolation">Krisp Isolation</option>
            <option value="raw">Raw Mic</option>
          </select>
          <select aria-label="Filter by pipeline" value={query.pipeline} onChange={(event) => apply({ pipeline: event.target.value })}>
            <option value="">All pipelines</option>
            <option value="modular">Modular</option>
            <option value="realtime">OpenAI Realtime</option>
          </select>
        </div>
        <div className="filter-actions">
          <button type="button" className="ghost" onClick={reset}>Reset</button>
          {canExport && !pending ? (
            <a className="ghost" download href={csvHref(query)} title="Download up to 200 matching sessions">
              <Download size={14} /> Export CSV
            </a>
          ) : (
            <button className="ghost" type="button" disabled title={pending ? "Apply your search to export" : "No results to export"}>
              <Download size={14} /> Export CSV
            </button>
          )}
        </div>
      </form>
    </Widget>
  );
}

function SessionRow({ record, group, checked, onSelect }: {
  record: FeedbackRecord;
  group: string;
  checked: boolean;
  onSelect: (id: string) => void;
}) {
  const date = new Date(record.created_at);
  const item = useRef<HTMLLabelElement>(null);

  // A sidebar selection or refreshed list can place the checked row off screen.
  // Scroll only the list so the page and the user's current focus stay in place.
  useLayoutEffect(() => {
    const row = item.current;
    if (!checked || !row) return;
    const viewport = row.offsetParent;
    if (!viewport) return;
    const padding = 8;
    const top = row.offsetTop - padding;
    const bottom = row.offsetTop + row.offsetHeight + padding;
    if (top < viewport.scrollTop) viewport.scrollTop = top;
    else if (bottom > viewport.scrollTop + viewport.clientHeight) viewport.scrollTop = bottom - viewport.clientHeight;
  }, [checked]);

  return (
    <label className="session-row" ref={item}>
      <input type="radio" name={group} value={record.session_id} checked={checked} onChange={() => onSelect(record.session_id)} />
      <span className="session-card">
        <span className="row-top">
          <strong>{record.product_area}</strong>
          {checked && <Check size={16} aria-hidden="true" />}
          <em className="tag tag-info num">{record.csat_score}/5</em>
        </span>
        <span className="row-meta">
          <span>{record.source === "live" ? "Live" : "Demo"} · {labelRoute(record.route_mode)}</span>
          <span className="mono">{record.session_id.slice(0, 8)}</span>
        </span>
        {Number.isFinite(date.getTime()) && <time dateTime={record.created_at}>{sessionDate.format(date)}</time>}
      </span>
    </label>
  );
}

function ReportDetail({ selected, notify }: { selected: FeedbackRecord; notify: (message: string) => void }) {
  const [showTranscript, setShowTranscript] = useState(false);
  const transcriptId = useId();
  const pipeline = selected.pipeline_mode === "modular" ? "Modular" : "OpenAI Realtime";
  const resource = `/api/feedback/${encodeURIComponent(selected.session_id)}`;
  return (
    <Widget
      className="report-detail"
      title={selected.product_area}
      subtitle={`${selected.source === "live" ? "Live" : "Demo"} · ${pipeline} · ${labelRoute(selected.route_mode)}`}
      actions={
        <>
          <span className="tag tag-info num">{selected.csat_score}/5</span>
          <CopyReportButton report={selected} notify={notify} label="Copy MD" />
          <a className="ghost" href={`${resource}/export.md`} download aria-label="Download MD report" title="Download Markdown with transcript">
            <Download size={14} /> MD
          </a>
          <a className="ghost" href={`${resource}/export.json`} download aria-label="Download JSON report" title="Download the complete record as JSON">
            <Download size={14} /> JSON
          </a>
        </>
      }
      bodyClassName="prose"
    >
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
      <AudioMetrics report={selected} />
      <button type="button" className="disclosure" aria-controls={transcriptId} aria-expanded={showTranscript} onClick={() => setShowTranscript((open) => !open)}>
        {showTranscript ? "Hide transcript" : "Show transcript"} <ChevronDown size={16} />
      </button>
      <div id={transcriptId} hidden={!showTranscript}>
        {showTranscript && <Transcript turns={selected.transcript} />}
      </div>
    </Widget>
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

function csvHref(query: ReportQuery): string {
  const params = new URLSearchParams();
  if (query.route) params.set("route", query.route);
  if (query.pipeline) params.set("pipeline", query.pipeline);
  if (query.sentiment) params.set("sentiment", query.sentiment);
  if (query.q) params.set("q", query.q);
  const text = params.toString();
  return text ? `/api/sessions/export.csv?${text}` : "/api/sessions/export.csv";
}
