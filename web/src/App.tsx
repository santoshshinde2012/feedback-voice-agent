import { useEffect, useState } from "react";
import { fetchConfig, fetchFeedback } from "./api";
import { Architecture } from "./components/Architecture";
import { Reports } from "./components/Reports";
import { Studio } from "./components/Studio";
import type { FeedbackRecord, PipelineId, RouteId, StudioConfig } from "./types";

type View = "studio" | "reports" | "architecture";

export function App() {
  const [config, setConfig] = useState<StudioConfig | null>(null);
  const [records, setRecords] = useState<FeedbackRecord[]>([]);
  const [view, setView] = useState<View>(viewFromPath(window.location.pathname));
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [route, setRoute] = useState<RouteId>("krisp_split_path");
  const [pipeline, setPipeline] = useState<PipelineId>("modular");

  useEffect(() => {
    void Promise.all([fetchConfig(), fetchFeedback()])
      .then(([nextConfig, nextRecords]) => {
        setConfig(nextConfig);
        setRecords(nextRecords);
        setRoute(nextConfig.default_route);
        setPipeline(nextConfig.default_pipeline);
        if (nextRecords[0]) {
          setSelectedId(nextRecords[0].session_id);
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "The studio could not load.");
      });
  }, []);

  function show(next: View) {
    setView(next);
    const path = next === "studio" ? "/" : `/${next}`;
    window.history.pushState({}, "", path);
  }

  if (error) {
    return (
      <main className="shell">
        <p className="error">{error}</p>
      </main>
    );
  }
  if (!config) {
    return (
      <main className="shell">
        <p className="status">Loading the studio…</p>
      </main>
    );
  }

  return (
    <div className="shell">
      <header>
        <div>
          <p className="eyebrow">Product feedback voice agent</p>
          <h1>Feedback Studio</h1>
        </div>
        <nav>
          <button type="button" className={view === "studio" ? "selected" : ""} onClick={() => show("studio")}>
            Studio
          </button>
          <button type="button" className={view === "reports" ? "selected" : ""} onClick={() => show("reports")}>
            Reports
          </button>
          <button
            type="button"
            className={view === "architecture" ? "selected" : ""}
            onClick={() => show("architecture")}
          >
            Architecture
          </button>
        </nav>
      </header>
      {view === "studio" ? (
        <Studio
          config={config}
          route={route}
          pipeline={pipeline}
          onRoute={setRoute}
          onPipeline={setPipeline}
          onSaved={(record) => {
            setRecords((current) => [record, ...current.filter((item) => item.session_id !== record.session_id)]);
            setSelectedId(record.session_id);
            setRoute(record.route_mode);
            setPipeline(record.pipeline_mode);
          }}
        />
      ) : null}
      {view === "reports" ? (
        <Reports records={records} selectedId={selectedId} onSelect={setSelectedId} />
      ) : null}
      {view === "architecture" ? <Architecture config={config} route={route} pipeline={pipeline} /> : null}
      <footer>Calls keep the transcript and the feedback record. Raw audio is not stored.</footer>
    </div>
  );
}

function viewFromPath(path: string): View {
  if (path.startsWith("/reports")) return "reports";
  if (path.startsWith("/architecture")) return "architecture";
  return "studio";
}
