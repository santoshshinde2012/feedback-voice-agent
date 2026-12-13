import type { FeedbackRecord, FeedbackStats, StudioConfig, StudioEvent } from "../types";
import { ApiError, requestJson } from "./http";

export async function fetchConfig(signal?: AbortSignal): Promise<StudioConfig> {
  return requestJson<StudioConfig>("/api/config", { signal });
}

export async function fetchFeedback(
  query: { route?: string; pipeline?: string; sentiment?: string; q?: string },
  signal?: AbortSignal,
): Promise<FeedbackRecord[]> {
  const params = new URLSearchParams();
  if (query.route) params.set("route", query.route);
  if (query.pipeline) params.set("pipeline", query.pipeline);
  if (query.sentiment) params.set("sentiment", query.sentiment);
  if (query.q) params.set("q", query.q);
  const body = await requestJson<{ sessions: FeedbackRecord[] }>(
    `/api/feedback?${params.toString()}`,
    { signal },
  );
  return body.sessions;
}

export async function fetchStats(signal?: AbortSignal): Promise<FeedbackStats> {
  return requestJson<FeedbackStats>("/api/feedback/stats", { signal });
}

export async function fetchRecord(sessionId: string, signal?: AbortSignal): Promise<FeedbackRecord> {
  return requestJson<FeedbackRecord>(`/api/feedback/${sessionId}`, { signal });
}

export async function startDemo(
  input: { route: string; pipeline: string; paceMs: number },
  signal?: AbortSignal,
): Promise<{ sessionId: string }> {
  const body = await requestJson<{ session_id: string }>("/api/demo/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      route: input.route,
      pipeline: input.pipeline,
      pace_ms: input.paceMs,
      wait: false,
    }),
    signal,
  });
  return { sessionId: body.session_id };
}

export async function openLiveSession(
  input: { route: string; pipeline: string },
  signal?: AbortSignal,
): Promise<{ sessionId: string }> {
  const body = await requestJson<{ session_id: string }>("/api/live/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ route: input.route, pipeline: input.pipeline }),
    signal,
  });
  return { sessionId: body.session_id };
}

export async function streamSession(
  sessionId: string,
  onEvent: (event: StudioEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(`/api/demo/sessions/${sessionId}/events`, { signal });
  if (!response.ok || !response.body) {
    throw new ApiError(response.statusText, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (!signal.aborted) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((item) => item.startsWith("data:"));
      if (!line) continue;
      const event = JSON.parse(line.slice(5).trim()) as StudioEvent;
      onEvent(event);
      if (event.kind === "done" || event.kind === "error") return;
    }
  }
}

export async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("aria-hidden", "true");
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
}
