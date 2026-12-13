import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { StudioConfig, StudioEvent } from "../types";

const client = vi.hoisted(() => ({
  startDemo: vi.fn(),
  streamSession: vi.fn(),
  fetchRecord: vi.fn(),
  fetchSessionWhenSaved: vi.fn(),
  openLiveSession: vi.fn(),
}));

vi.mock("../api/client", () => client);

import { useStudioCall } from "./useStudioCall";

const config = {
  live_ready: false,
  openai_configured: false,
  krisp_cloud_configured: false,
  krisp_viva_configured: false,
  krisp_backend: "deterministic",
  default_route: "krisp_split_path",
  default_pipeline: "modular",
  demo_pace_ms: 0,
  audio_stored: false,
  webrtc_ready: true,
  sqlite_ready: true,
  routes: [],
  pipelines: [],
  budget: [],
  plans: { modular: [], realtime: [] },
} satisfies StudioConfig;

beforeEach(() => {
  vi.clearAllMocks();
});

it("keeps the demo error and does not ask for a report that was never saved", async () => {
  client.startDemo.mockResolvedValue({ sessionId: "s-1" });
  client.streamSession.mockImplementation(async (_id: string, onEvent: (event: StudioEvent) => void) => {
    onEvent({ session_id: "s-1", kind: "error", payload: { message: "The demo call failed." } } as StudioEvent);
  });
  const onSaved = vi.fn();
  const { result } = renderHook(() =>
    useStudioCall({ config, route: "krisp_split_path", pipeline: "modular", onSaved, notify: () => undefined }),
  );
  await act(async () => {
    await result.current.runDemo();
  });
  expect(client.fetchRecord).not.toHaveBeenCalled();
  expect(onSaved).not.toHaveBeenCalled();
  expect(result.current.state).toBe("error");
  expect(result.current.guidance).toBe("The demo call failed.");
});
