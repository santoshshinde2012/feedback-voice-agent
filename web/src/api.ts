import type { FeedbackRecord, FeedbackStats, StudioConfig, StudioEvent } from "./types";

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? response.statusText;
  } catch {
    return response.statusText;
  }
}

export async function fetchConfig(): Promise<StudioConfig> {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as StudioConfig;
}

export async function fetchFeedback(query: {
  route?: string;
  pipeline?: string;
  sentiment?: string;
  q?: string;
}): Promise<FeedbackRecord[]> {
  const params = new URLSearchParams();
  if (query.route) params.set("route", query.route);
  if (query.pipeline) params.set("pipeline", query.pipeline);
  if (query.sentiment) params.set("sentiment", query.sentiment);
  if (query.q) params.set("q", query.q);
  const response = await fetch(`/api/feedback?${params.toString()}`);
  if (!response.ok) throw new Error(await readError(response));
  const body = (await response.json()) as { sessions: FeedbackRecord[] };
  return body.sessions;
}

export async function fetchStats(): Promise<FeedbackStats> {
  const response = await fetch("/api/feedback/stats");
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as FeedbackStats;
}

export async function startDemo(input: {
  route: string;
  pipeline: string;
  paceMs: number;
}): Promise<{ sessionId: string }> {
  const response = await fetch("/api/demo/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      route: input.route,
      pipeline: input.pipeline,
      pace_ms: input.paceMs,
      wait: false,
    }),
  });
  if (!response.ok) throw new Error(await readError(response));
  const body = (await response.json()) as { session_id: string };
  return { sessionId: body.session_id };
}

export async function openLiveSession(input: {
  route: string;
  pipeline: string;
}): Promise<{ sessionId: string }> {
  const response = await fetch("/api/live/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ route: input.route, pipeline: input.pipeline }),
  });
  if (!response.ok) throw new Error(await readError(response));
  const body = (await response.json()) as { session_id: string };
  return { sessionId: body.session_id };
}

export async function streamSession(
  sessionId: string,
  onEvent: (event: StudioEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(`/api/demo/sessions/${sessionId}/events`, { signal });
  if (!response.ok || !response.body) throw new Error(await readError(response));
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
