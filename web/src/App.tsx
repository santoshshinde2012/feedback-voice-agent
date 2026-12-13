import { AudioLines, LayoutDashboard, Menu, Waypoints, X } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchConfig, fetchFeedback, fetchStats } from "./api";
import { Reports } from "./components/Reports";
import { Studio } from "./components/Studio";
import { SystemView } from "./components/System";
import type { FeedbackRecord, FeedbackStats, PipelineId, RouteId, StudioConfig, Workspace } from "./types";

export function App() {
  const [config, setConfig] = useState<StudioConfig | null>(null);
  const [records, setRecords] = useState<FeedbackRecord[]>([]);
  const [stats, setStats] = useState<FeedbackStats | null>(null);
  const [view, setView] = useState<Workspace>(viewFromPath(window.location.pathname));
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [route, setRoute] = useState<RouteId>("krisp_split_path");
  const [pipeline, setPipeline] = useState<PipelineId>("modular");
  const [navOpen, setNavOpen] = useState(false);
  const [toast, setToast] = useState("");
  const [query, setQuery] = useState({ route: "", pipeline: "", sentiment: "", q: "" });

  useEffect(() => {
    void reload().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "The studio could not load.");
    });
  }, []);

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

  async function reload(next = query) {
    const [nextConfig, nextRecords, nextStats] = await Promise.all([
      fetchConfig(),
      fetchFeedback(next),
      fetchStats(),
    ]);
    setConfig(nextConfig);
    setRecords(nextRecords);
    setStats(nextStats);
    setRoute((current) => current || nextConfig.default_route);
    setPipeline((current) => current || nextConfig.default_pipeline);
    if (!selectedId && nextRecords[0]) setSelectedId(nextRecords[0].session_id);
  }

  function show(next: Workspace) {
    setView(next);
    setNavOpen(false);
    const path = next === "studio" ? "/" : `/${next}`;
    window.history.pushState({}, "", path);
  }

  function notify(message: string) {
    setToast(message);
  }

  if (error) {
    return (
      <main className="boot">
        <p className="guidance">{error}</p>
      </main>
    );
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

  return (
    <div className={navOpen ? "app nav-open" : "app"}>
      <button
        type="button"
        className="menu"
        aria-label={navOpen ? "Close navigation" : "Open navigation"}
        aria-expanded={navOpen}
        onClick={() => setNavOpen((open) => !open)}
      >
        {navOpen ? <X size={18} /> : <Menu size={18} />}
      </button>
      <aside className="sidebar" aria-label="Workspaces">
        <div className="brand">
          <span className="mark" aria-hidden="true">F</span>
          <div>
            <strong>Feedback</strong>
            <p>Voice studio</p>
          </div>
        </div>
        <nav>
          <button type="button" className={view === "studio" ? "on" : ""} onClick={() => show("studio")}>
            <AudioLines size={18} /> Studio
          </button>
          <button type="button" className={view === "reports" ? "on" : ""} onClick={() => show("reports")}>
            <LayoutDashboard size={18} /> Reports
          </button>
          <button type="button" className={view === "system" ? "on" : ""} onClick={() => show("system")}>
            <Waypoints size={18} /> System
          </button>
        </nav>
        <p className={liveReady ? "ready live" : "ready"} role="status" aria-label="System readiness">
          <span className="dot" aria-hidden="true" />
          {liveReady ? "Live ready" : "Demo mode"}
        </p>
      </aside>
      <main>
        {view === "studio" ? (
          <Studio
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
            onQuery={(next) => {
              setQuery(next);
              void reload(next);
            }}
          />
        ) : null}
        {view === "system" ? <SystemView config={config} route={route} pipeline={pipeline} /> : null}
      </main>
      {toast ? (
        <div className="toast" role="status" aria-live="polite">
          {toast}
        </div>
      ) : null}
    </div>
  );
}

function viewFromPath(path: string): Workspace {
  if (path.startsWith("/reports")) return "reports";
  if (path.startsWith("/system") || path.startsWith("/architecture")) return "system";
  return "studio";
}
