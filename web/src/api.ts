import type { FeedbackRecord, StudioConfig, StudioEvent } from "./types";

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
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as StudioConfig;
}

export async function fetchFeedback(): Promise<FeedbackRecord[]> {
  const response = await fetch("/api/feedback");
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  const body = (await response.json()) as { sessions: FeedbackRecord[] };
  return body.sessions;
}

export async function fetchOne(sessionId: string): Promise<FeedbackRecord> {
  const response = await fetch(`/api/feedback/${sessionId}`);
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as FeedbackRecord;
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
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  const body = (await response.json()) as { session_id: string };
  return { sessionId: body.session_id };
}

export async function openLiveSession(input: {
  route: string;
  pipeline: string;
}): Promise<{ sessionId: string; offerPath: string }> {
  const response = await fetch("/api/live/sessions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ route: input.route, pipeline: input.pipeline }),
  });
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  const body = (await response.json()) as { session_id: string; offer_path: string };
  return { sessionId: body.session_id, offerPath: body.offer_path };
}

export async function streamSession(
  sessionId: string,
  onEvent: (event: StudioEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(`/api/demo/sessions/${sessionId}/events`, { signal });
  if (!response.ok || !response.body) {
    throw new Error(await readError(response));
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (!signal.aborted) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((item) => item.startsWith("data:"));
      if (!line) {
        continue;
      }
      const event = JSON.parse(line.slice(5).trim()) as StudioEvent;
      onEvent(event);
      if (event.kind === "done" || event.kind === "error") {
        return;
      }
    }
  }
}
