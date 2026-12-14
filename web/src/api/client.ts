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
  input: { route: string; pipeline: string; paceMs: number; scenarioId: string },
  signal?: AbortSignal,
): Promise<{ sessionId: string }> {
  const body = await requestJson<{ session_id: string }>("/api/demo/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      route: input.route,
      pipeline: input.pipeline,
      scenario_id: input.scenarioId,
      pace_ms: input.paceMs,
      wait: false,
    }),
    signal,
  });
  return { sessionId: body.session_id };
}

export async function fetchSession(sessionId: string, signal?: AbortSignal): Promise<FeedbackRecord> {
  return requestJson<FeedbackRecord>(`/api/sessions/${sessionId}`, { signal });
}

// A live call is saved after the OpenAI extractor reads the transcript, which takes a few
// seconds. Poll for about twenty seconds before the studio gives up on the report.
export const savedPauses = [0, 300, 600, 1000, 1500, 2000, 2500, 3000, 3000, 3000, 4000];

export async function fetchSessionWhenSaved(
  sessionId: string,
  signal?: AbortSignal,
  pauses: number[] = savedPauses,
): Promise<FeedbackRecord> {
  let lastError: unknown;
  for (const pause of pauses) {
    if (pause > 0) await wait(pause, signal);
    try {
      return await fetchSession(sessionId, signal);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        lastError = error;
        continue;
      }
      throw error;
    }
  }
  if (lastError instanceof Error) throw lastError;
  throw new Error("The saved report is not ready.");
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
  try {
    while (!signal.aborted) {
      const { value, done } = await reader.read();
      if (signal.aborted) return;
      if (done) throw new Error("The demo connection ended early. Check Feedback Reports for the saved call.");
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split(/\r?\n\r?\n/);
      buffer = chunks.pop() ?? "";
      for (const chunk of chunks) {
        const line = chunk.split("\n").find((item) => item.startsWith("data:"));
        if (!line) continue;
        const event = JSON.parse(line.slice(5).trim()) as StudioEvent;
        onEvent(event);
        if (signal.aborted || event.kind === "done" || event.kind === "error") return;
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("aria-hidden", "true");
    area.style.position = "fixed";
    area.style.opacity = "0";
    const focused = document.activeElement;
    document.body.appendChild(area);
    try {
      area.select();
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      area.remove();
      if (focused instanceof HTMLElement) focused.focus({ preventScroll: true });
    }
  }
}
