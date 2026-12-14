import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { RouteId, StudioConfig, StudioEvent } from "../types";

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

type Callbacks = {
  onDisconnected: () => void;
  onBotTranscript: (data: { text: string }) => void;
  onTrackStarted: (track: Pick<MediaStreamTrack, "stop">, participant: { local: boolean }) => void;
  onDeviceError: (error: { devices: string[]; type: string }) => void;
};

const media = vi.hoisted(() => ({
  connect: vi.fn(),
  disconnect: vi.fn(),
  enableMic: vi.fn(),
  callbacks: {} as Callbacks,
}));

vi.mock("@pipecat-ai/small-webrtc-transport", () => ({ SmallWebRTCTransport: class {} }));
vi.mock("@pipecat-ai/client-js", () => ({
  PipecatClient: class {
    constructor({ callbacks }: { callbacks: Callbacks }) {
      media.callbacks = callbacks;
    }
    connect = media.connect;
    disconnect = media.disconnect;
    enableMic = media.enableMic;
  },
}));

function renderLive() {
  const liveConfig = { ...config, openai_configured: true, live_ready: true };
  const onSaved = vi.fn();
  const notify = vi.fn();
  client.openLiveSession.mockResolvedValue({ sessionId: "live-1" });
  media.disconnect.mockImplementation(async () => media.callbacks.onDisconnected());
  const hook = renderHook(() =>
    useStudioCall({ config: liveConfig, route: "raw", pipeline: "modular", onSaved, notify }),
  );
  return { ...hook, onSaved, notify };
}

it("does not switch a demo to a metered call when Raw Mic becomes available", () => {
  const openaiOnly = { ...config, live_ready: true, openai_configured: true };
  const { result, rerender } = renderHook(
    ({ route }: { route: RouteId }) =>
      useStudioCall({ config: openaiOnly, route, pipeline: "modular", onSaved: vi.fn(), notify: vi.fn() }),
    { initialProps: { route: "krisp_split_path" as RouteId } },
  );
  expect(result.current.mode).toBe("demo");
  rerender({ route: "raw" });
  expect(result.current.liveReason).toBe("");
  expect(result.current.mode).toBe("demo");
  act(() => result.current.setMode("live"));
  rerender({ route: "krisp_split_path" });
  expect(result.current.mode).toBe("live");
  expect(result.current.liveReason).toMatch(/Raw Mic/);
});

it("cancels a demo stream and ignores late events when End is pressed", async () => {
  const { result, onSaved, notify } = renderLive();
  act(() => result.current.setMode("demo"));
  client.startDemo.mockResolvedValue({ sessionId: "demo-1" });
  client.streamSession.mockImplementationOnce(async (_id, onEvent) => {
    await result.current.endCall();
    onEvent({ kind: "error", payload: { message: "Stale event" } });
  });
  await act(() => result.current.runDemo("quiet_checkout"));
  expect(client.streamSession.mock.calls[0][2].aborted).toBe(true);
  expect(result.current.mode).toBe("demo");
  expect(result.current.state).toBe("idle");
  expect(notify).toHaveBeenCalledWith(expect.stringMatching(/report may still be saved/i));
  expect(client.fetchRecord).not.toHaveBeenCalled();
  expect(onSaved).not.toHaveBeenCalled();
});

it("cancels a pending live connection and ignores late transcripts", async () => {
  const { result } = renderLive();
  const stop = vi.fn();
  media.connect.mockImplementationOnce(async () => {
    await result.current.endCall();
    media.callbacks.onTrackStarted({ stop }, { local: true });
    media.callbacks.onBotTranscript({ text: "Stale transcript" });
  });
  await act(() => result.current.runLive());
  expect(stop).toHaveBeenCalledTimes(1);
  expect(media.disconnect).toHaveBeenCalledTimes(1);
  expect(result.current.live).toBeNull();
  expect(result.current.turns).toEqual([]);
  expect(result.current.state).toBe("idle");
  expect(client.fetchSessionWhenSaved).not.toHaveBeenCalled();
});

it("aborts report polling when leaving the Studio", async () => {
  const { result, onSaved, unmount } = renderLive();
  client.fetchSessionWhenSaved.mockImplementationOnce(async () => {
    unmount();
    return { session_id: "live-1", telemetry: {} };
  });
  await act(() => result.current.runLive());
  await act(() => result.current.endCall());
  expect(client.fetchSessionWhenSaved.mock.calls[0][1].aborted).toBe(true);
  expect(onSaved).not.toHaveBeenCalled();
});

it("releases the microphone when leaving the Studio", async () => {
  const { result, unmount } = renderLive();
  await act(() => result.current.runLive());
  expect(result.current.live).not.toBeNull();
  unmount();
  expect(media.disconnect).toHaveBeenCalledTimes(1);
  expect(client.fetchSessionWhenSaved).not.toHaveBeenCalled();
});

it("does not enter a live call after a denied microphone prompt", async () => {
  const { result } = renderLive();
  media.connect.mockImplementationOnce(async () => {
    media.callbacks.onDeviceError({ devices: ["mic"], type: "permissions" });
  });
  await act(() => result.current.runLive());
  expect(media.disconnect).toHaveBeenCalledTimes(1);
  expect(result.current.state).toBe("error");
  expect(result.current.guidance).toMatch(/allow microphone access/i);
  act(() => result.current.setMode("demo"));
  expect(result.current.state).toBe("idle");
  expect(result.current.guidance).toBe("");
});

it("excludes microphone setup and report generation from the call timer", async () => {
  vi.useFakeTimers();
  try {
    const { result } = renderLive();
    let allowMic!: () => void;
    const connecting = new Promise<void>((resolve) => { allowMic = resolve; });
    media.connect.mockReturnValueOnce(connecting);
    let opening!: Promise<void>;
    await act(async () => { opening = result.current.runLive(); });
    act(() => vi.advanceTimersByTime(3000));
    expect(result.current.seconds).toBe(0);
    await act(async () => {
      allowMic();
      await opening;
    });
    act(() => vi.advanceTimersByTime(2000));
    act(() => media.callbacks.onBotTranscript({ text: "How was the transfer?" }));
    act(() => vi.advanceTimersByTime(1000));
    expect(result.current.seconds).toBe(3);
    let save!: () => void;
    const saving = new Promise<void>((resolve) => { save = resolve; });
    client.fetchSessionWhenSaved.mockImplementationOnce(async () => {
      await saving;
      return { session_id: "live-1", telemetry: { caller_turns: 1, agent_turns: 1, bystander_turns: 0 } };
    });
    let closing!: Promise<void>;
    await act(async () => { closing = result.current.endCall(); });
    expect(result.current.state).toBe("extracting");
    act(() => vi.advanceTimersByTime(4000));
    expect(result.current.seconds).toBe(3);
    await act(async () => {
      save();
      await closing;
    });
    expect(result.current.seconds).toBe(3);
  } finally {
    vi.useRealTimers();
  }
});

it("displays finalized live turns even if the browser missed or split an utterance", async () => {
  const { result } = renderLive();
  const saved = {
    session_id: "live-1",
    source: "live",
    telemetry: { caller_turns: 1, agent_turns: 1, bystander_turns: 0 },
    transcript: [
      { turn_index: 0, role: "agent", text: "How was the transfer?" },
      { turn_index: 1, role: "caller", text: "It was smooth." },
    ],
  };
  client.fetchSessionWhenSaved.mockResolvedValueOnce(saved);
  await act(() => result.current.runLive());
  act(() => {
    media.callbacks.onBotTranscript({ text: "How was" });
    media.callbacks.onBotTranscript({ text: "the transfer?" });
  });
  expect(result.current.receivedAt[1]).toBeTruthy();
  await act(() => result.current.endCall());
  act(() => result.current.setMode("demo"));
  expect(result.current.turns).toEqual(saved.transcript);
  expect(result.current.receivedAt[1]).toBeUndefined();
  expect(result.current.report).toEqual(saved);
  expect(result.current.state).toBe("saved");
});

it("does not show Saved when the live report cannot be confirmed", async () => {
  const { result, onSaved } = renderLive();
  client.fetchSessionWhenSaved.mockRejectedValueOnce(new Error("Timeout"));
  await act(() => result.current.runLive());
  act(() => result.current.toggleMute());
  expect(media.enableMic).toHaveBeenCalledWith(false);
  await act(() => result.current.endCall());
  expect(media.disconnect).toHaveBeenCalledTimes(1);
  expect(client.fetchSessionWhenSaved).toHaveBeenCalledTimes(1);
  expect(result.current.muted).toBe(false);
  expect(result.current.state).toBe("error");
  expect(result.current.guidance).toContain("Feedback Reports");
  expect(onSaved).not.toHaveBeenCalled();
});

it("collects the report once when the remote peer ends the call", async () => {
  const { result, onSaved } = renderLive();
  const saved = { session_id: "live-1", telemetry: { caller_turns: 1, agent_turns: 1, bystander_turns: 0 } };
  client.fetchSessionWhenSaved.mockResolvedValueOnce(saved);
  await act(() => result.current.runLive());
  await act(async () => {
    media.callbacks.onDisconnected();
    media.callbacks.onDisconnected();
  });
  expect(result.current.state).toBe("saved");
  expect(onSaved).toHaveBeenCalledWith(saved);
  expect(client.fetchSessionWhenSaved).toHaveBeenCalledTimes(1);
  expect(result.current.counters.turns).toBe(2);
});

it("saves once when End races a remote disconnect in the same render", async () => {
  const { result, onSaved } = renderLive();
  client.fetchSessionWhenSaved.mockResolvedValueOnce({
    session_id: "live-1", telemetry: { caller_turns: 1, agent_turns: 1, bystander_turns: 0 },
  });
  await act(() => result.current.runLive());
  await act(async () => {
    media.callbacks.onDisconnected();
    await result.current.endCall();
  });
  expect(client.fetchSessionWhenSaved).toHaveBeenCalledTimes(1);
  expect(onSaved).toHaveBeenCalledTimes(1);
  expect(result.current.state).toBe("saved");
});
