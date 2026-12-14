import { useCallback, useEffect, useState } from "react";
import { fetchConfig, fetchFeedback, fetchStats } from "../api/client";
import type { FeedbackRecord, FeedbackStats, PipelineId, RouteId, StudioConfig } from "../types";

export type ReportQuery = { route: string; pipeline: string; sentiment: string; q: string };

const emptyQuery: ReportQuery = { route: "", pipeline: "", sentiment: "", q: "" };

interface WorkspaceSnapshot {
  config: StudioConfig;
  records: FeedbackRecord[];
  stats: FeedbackStats;
  query: ReportQuery;
}

export function useWorkspace() {
  const [snapshot, setSnapshot] = useState<WorkspaceSnapshot | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState<ReportQuery>(emptyQuery);
  const [route, setRoute] = useState<RouteId>();
  const [pipeline, setPipeline] = useState<PipelineId>();
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    void Promise.all([
      fetchConfig(controller.signal),
      fetchFeedback(query, controller.signal),
      fetchStats(controller.signal),
    ])
      .then(([config, records, stats]) => {
        if (controller.signal.aborted) return;
        setSnapshot({ config, records, stats, query });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error && err.message ? err.message : "The studio could not load.");
        controller.abort();
      });
    return () => controller.abort();
  }, [query, tick]);

  const config = snapshot?.config ?? null;
  // The global totals and configuration remain useful while a new filter is loading.
  // Never pair a previous search's detail panel or download links with the new filter.
  const matchesQuery = snapshot?.query === query;
  return {
    config,
    records: matchesQuery ? snapshot.records : [],
    stats: snapshot?.stats ?? null,
    loadingReports: !matchesQuery && !error,
    error,
    query,
    setQuery,
    route: route ?? config?.default_route ?? "krisp_split_path",
    setRoute,
    pipeline: pipeline ?? config?.default_pipeline ?? "modular",
    setPipeline,
    reload,
  };
}
