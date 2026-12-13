import { useCallback, useEffect, useState } from "react";
import { fetchConfig, fetchFeedback, fetchStats } from "../api/client";
import type { FeedbackRecord, FeedbackStats, PipelineId, RouteId, StudioConfig } from "../types";

export type ReportQuery = { route: string; pipeline: string; sentiment: string; q: string };

const emptyQuery: ReportQuery = { route: "", pipeline: "", sentiment: "", q: "" };

export function useWorkspace() {
  const [config, setConfig] = useState<StudioConfig | null>(null);
  const [records, setRecords] = useState<FeedbackRecord[]>([]);
  const [stats, setStats] = useState<FeedbackStats | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState<ReportQuery>(emptyQuery);
  const [route, setRoute] = useState<RouteId>("krisp_split_path");
  const [pipeline, setPipeline] = useState<PipelineId>("modular");
  const [tick, setTick] = useState(0);

  const reload = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([
      fetchConfig(controller.signal),
      fetchFeedback(query, controller.signal),
      fetchStats(controller.signal),
    ])
      .then(([nextConfig, nextRecords, nextStats]) => {
        if (controller.signal.aborted) return;
        setConfig(nextConfig);
        setRecords(nextRecords);
        setStats(nextStats);
        setRoute((current) => current || nextConfig.default_route);
        setPipeline((current) => current || nextConfig.default_pipeline);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "The studio could not load.");
      });
    return () => controller.abort();
  }, [query, tick]);

  return {
    config,
    records,
    stats,
    error,
    query,
    setQuery,
    route,
    setRoute,
    pipeline,
    setPipeline,
    reload,
  };
}
