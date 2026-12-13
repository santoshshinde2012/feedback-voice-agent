import { AudioLines, LayoutDashboard, Menu, Moon, Plus, Sun, Waypoints, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Reports } from "./components/Reports";
import { Studio } from "./components/Studio";
import { SystemView } from "./components/System";
import { useTheme } from "./hooks/useTheme";
import { useWorkspace } from "./hooks/useWorkspace";
import type { Workspace } from "./types";

export function App() {
  const workspace = useWorkspace();
  const { theme, toggle } = useTheme();
  const [view, setView] = useState<Workspace>(viewFromPath(window.location.pathname));
  const [selectedId, setSelectedId] = useState("");
  const [navOpen, setNavOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [toast, setToast] = useState("");
  const [sessionKey, setSessionKey] = useState(0);
  const { config, records, stats, error, query, setQuery, route, setRoute, pipeline, setPipeline, reload } = workspace;

  useEffect(() => {
    if (!selectedId && records[0]) setSelectedId(records[0].session_id);
  }, [records, selectedId]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2800);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setNavOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function show(next: Workspace) {
    setView(next);
    setNavOpen(false);
    window.history.pushState({}, "", next === "studio" ? "/" : `/${next}`);
  }

  function notify(message: string) {
    setToast(message);
  }

  function openReport(id: string) {
    setSelectedId(id);
    show("reports");
  }

  if (error) {
    return <main className="boot"><p className="guidance">{error}</p></main>;
  }
  if (!config) {
    return (
      <main className="boot" aria-busy="true">
        <div className="skeleton title" />
        <div className="skeleton block" />
        <div className="skeleton block" />
      </main>
    );
  }

  const liveReady = config.openai_configured;
  const krispReady = config.krisp_cloud_configured || config.krisp_viva_configured;
  const count = stats?.total_calls ?? records.length;

  return (
    <div className={`${navOpen ? "app nav-open" : "app"}${collapsed ? " rail-collapsed" : ""}`}>
      <button
        type="button"
        className="menu"
        aria-label={navOpen ? "Close navigation" : "Open navigation"}
        aria-expanded={navOpen}
        onClick={() => setNavOpen((open) => !open)}
      >
        {navOpen ? <X size={18} /> : <Menu size={18} />}
      </button>
      <aside className="rail" aria-label="Workspaces">
        <div className="brand-row">
          <span className="spark" aria-hidden="true">✦</span>
          <div className="brand-copy hide-collapsed">
            <strong>Feedback Voice Studio</strong>
            <span>Enterprise workspace</span>
          </div>
          <button type="button" className="icon-btn" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed((value) => !value)}>
            <Menu size={18} />
          </button>
        </div>
        <button type="button" className="new-session" onClick={() => { setSessionKey((value) => value + 1); show("studio"); }}>
          <Plus size={16} /> <span className="hide-collapsed">New Session</span>
        </button>
        <nav>
          <button type="button" className={view === "studio" ? "on" : ""} onClick={() => show("studio")}>
            <AudioLines size={18} /> <span className="hide-collapsed">Voice Studio</span>
          </button>
          <button type="button" className={view === "reports" ? "on" : ""} onClick={() => show("reports")}>
            <LayoutDashboard size={18} /> <span className="hide-collapsed">Feedback Reports</span>
            <span className="badge hide-collapsed">{count}</span>
          </button>
          <button type="button" className={view === "system" ? "on" : ""} onClick={() => show("system")}>
            <Waypoints size={18} /> <span className="hide-collapsed">System & Architecture</span>
          </button>
        </nav>
        <div className="recent hide-collapsed">
          <h2>Recent sessions</h2>
          {records.slice(0, 6).map((record) => (
            <button key={record.session_id} type="button" className={selectedId === record.session_id && view === "reports" ? "on" : ""} onClick={() => openReport(record.session_id)}>
              {record.product_area}
              <small className="num">{record.csat_score}/5 · {record.session_id.slice(0, 8)}</small>
            </button>
          ))}
          {records.length === 0 ? <p className="muted">No sessions yet.</p> : null}
        </div>
        <div className="rail-foot">
          <button type="button" className="theme-toggle" onClick={toggle}>
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            <span className="hide-collapsed">{theme === "dark" ? "Light theme" : "Dark theme"}</span>
          </button>
          <p className="ready" role="status" aria-label="System readiness">
            <span className="dots" aria-hidden="true">
              <i className={liveReady ? "ok" : ""} title="OpenAI" />
              <i className={krispReady ? "ok" : ""} title="Krisp" />
              <i className="ok" title="Privacy" />
            </span>
            <span className="hide-collapsed">{liveReady ? "Live ready" : "Demo mode"}</span>
          </p>
        </div>
      </aside>
      <main>
        {view === "studio" ? (
          <Studio
            key={sessionKey}
            config={config}
            route={route}
            pipeline={pipeline}
            onRoute={setRoute}
            onPipeline={setPipeline}
            notify={notify}
            onSaved={(record) => {
              setSelectedId(record.session_id);
              void reload();
            }}
          />
        ) : null}
        {view === "reports" ? (
          <Reports
            records={records}
            stats={stats}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onOpenStudio={() => show("studio")}
            notify={notify}
            query={query}
            onQuery={setQuery}
          />
        ) : null}
        {view === "system" ? <SystemView config={config} route={route} pipeline={pipeline} /> : null}
      </main>
      {toast ? <div className="toast" role="status" aria-live="polite">{toast}</div> : null}
    </div>
  );
}

function viewFromPath(path: string): Workspace {
  if (path.startsWith("/reports")) return "reports";
  if (path.startsWith("/system") || path.startsWith("/architecture")) return "system";
  return "studio";
}

