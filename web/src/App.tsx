import { AudioLines, ChartNoAxesColumn, Menu, MessageSquare, Mic, Moon, PanelLeft, Plus, ShieldCheck, Sun, Waypoints, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Reports } from "./components/Reports";
import { Studio } from "./components/Studio";
import { SystemView } from "./components/System";
import { useTheme } from "./hooks/useTheme";
import { useWorkspace } from "./hooks/useWorkspace";
import type { Workspace } from "./types";

const workspaces = {
  studio: { title: "Voice Studio", icon: Mic },
  reports: { title: "Feedback Reports", icon: ChartNoAxesColumn },
  system: { title: "System & Architecture", icon: Waypoints },
} as const;

export function App() {
  const workspace = useWorkspace();
  const { theme, toggle } = useTheme();
  const [view, setView] = useState<Workspace>(viewFromPath(window.location.pathname));
  const [selectedId, setSelectedId] = useState("");
  const [navOpen, setNavOpen] = useState(false);
  const menu = useRef<HTMLButtonElement>(null);
  const closeMenu = useRef<HTMLButtonElement>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [toast, setToast] = useState("");
  const [sessionKey, setSessionKey] = useState(0);
  const { config, records, stats, error, loadingReports, query, setQuery, route, setRoute, pipeline, setPipeline, reload } = workspace;

  useEffect(() => {
    if (!selectedId && records[0]) setSelectedId(records[0].session_id);
  }, [records, selectedId]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2800);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    if (!navOpen) return;
    closeMenu.current?.focus();
    const desktop = window.matchMedia?.("(min-width: 960px)");
    const close = () => setNavOpen(false);
    desktop?.addEventListener("change", close);
    return () => {
      desktop?.removeEventListener("change", close);
      menu.current?.focus();
    };
  }, [navOpen]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setNavOpen(false);
    }
    function onNavigate() {
      setView(viewFromPath(window.location.pathname));
      setNavOpen(false);
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener("popstate", onNavigate);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("popstate", onNavigate);
    };
  }, []);

  function show(next: Workspace) {
    setView(next);
    setNavOpen(false);
    window.history.pushState({}, "", next === "studio" ? "/" : `/${next}`);
    document.scrollingElement?.scrollTo(0, 0);
  }

  function notify(message: string) {
    setToast(message);
  }

  function openReport(id: string) {
    setSelectedId(id);
    show("reports");
  }

  const failure = error && (
    <div className="guidance workspace-error" role="alert">
      <span>{config ? "Could not refresh reports. " : ""}{error}</span>
      <button type="button" className="ghost" onClick={reload}>Retry</button>
    </div>
  );
  if (!config) {
    if (failure) return <main className="boot">{failure}</main>;
    return (
      <main className="boot" aria-busy="true">
        <div className="skeleton title" />
        <div className="skeleton block" />
        <div className="skeleton block" />
      </main>
    );
  }

  const readiness = config.live_ready ? "Live ready" : "Demo mode";
  const themeLabel = theme === "dark" ? "Light theme" : "Dark theme";
  const sidebarLabel = collapsed ? "Expand sidebar" : "Collapse sidebar";
  const count = stats?.total_calls ?? records.length;

  return (
    <div className={`${navOpen ? "app nav-open" : "app"}${collapsed ? " rail-collapsed" : ""}`}>
      {navOpen && <div className="backdrop" aria-hidden="true" onClick={() => setNavOpen(false)} />}
      <aside id="navigation" className="rail" aria-label="Workspaces">
        <div className="brand-row">
          <span className="brand hide-collapsed">
            <AudioLines size={21} aria-hidden="true" /> Feedback Voice Studio
          </span>
          <button type="button" className="icon-btn collapse" aria-label={sidebarLabel} title={sidebarLabel} onClick={() => setCollapsed(!collapsed)}>
            <PanelLeft size={18} />
          </button>
          <button type="button" className="icon-btn mobile" ref={closeMenu} aria-label="Close navigation" onClick={() => setNavOpen(false)}>
            <X size={20} />
          </button>
        </div>
        <button type="button" className="new-session" title="New Session" aria-label="New Session" onClick={() => { setSessionKey((value) => value + 1); show("studio"); }}>
          <Plus size={18} /> <span className="hide-collapsed">New Session</span>
        </button>
        <nav>
          {(Object.keys(workspaces) as Workspace[]).map((id) => {
            const { title, icon: Icon } = workspaces[id];
            return (
              <button type="button" key={id} title={title} aria-label={title} aria-current={view === id ? "page" : undefined} onClick={() => show(id)}>
                <Icon size={18} /> <span className="hide-collapsed">{title}</span>
                {id === "reports" && <span className="badge hide-collapsed">{count}</span>}
              </button>
            );
          })}
        </nav>
        <div className="recent hide-collapsed">
          <h2>Recent sessions</h2>
          {records.slice(0, 6).map((record) => (
            <button key={record.session_id} type="button" className={selectedId === record.session_id && view === "reports" ? "on" : ""} onClick={() => openReport(record.session_id)}>
              <MessageSquare size={16} aria-hidden="true" />
              <span>
                <strong title={record.product_area}>{record.product_area}</strong>
                <small>{record.csat_score}/5 · {record.session_id.slice(0, 8)}</small>
              </span>
            </button>
          ))}
          {records.length === 0 && !error ? (
            <p className="muted">{loadingReports ? "Loading sessions…" : count ? "No matching sessions." : "No sessions yet."}</p>
          ) : null}
        </div>
        <div className="rail-foot">
          <button type="button" title={themeLabel} aria-label={themeLabel} onClick={toggle}>
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
            <span className="hide-collapsed">{themeLabel}</span>
          </button>
        </div>
      </aside>
      <main inert={navOpen}>
        <header className="page-head">
          <button type="button" className="icon-btn mobile" ref={menu} aria-label="Open navigation" aria-controls="navigation" aria-expanded={navOpen} onClick={() => setNavOpen(true)}>
            <Menu size={20} />
          </button>
          <h1>{workspaces[view].title}</h1>
          {!config.audio_stored && <span className="privacy"><ShieldCheck size={16} /> Audio is never stored</span>}
          <span className={config.live_ready ? "ready tag tag-ok" : "ready tag tag-info"} role="status" aria-label="System readiness">{readiness}</span>
        </header>
        {failure}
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
            loading={loadingReports}
            failed={Boolean(error)}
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

