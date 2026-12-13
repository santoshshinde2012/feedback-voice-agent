import { render, screen } from "@testing-library/react";
import { App } from "./App";
import type { StudioConfig } from "./types";

const config: StudioConfig = {
  live_ready: false,
  openai_configured: false,
  krisp_cloud_configured: false,
  krisp_viva_configured: false,
  krisp_backend: "deterministic",
  default_route: "krisp_split_path",
  default_pipeline: "modular",
  demo_pace_ms: 0,
  audio_stored: false,
  routes: [
    {
      route: "raw",
      title: "Raw",
      vad_hears: "Original microphone audio",
      stt_hears: "Original microphone audio",
      barge_in: "Bystander voices can open a turn",
      short_answers: "Kept",
      best_for: "A baseline",
    },
    {
      route: "krisp_isolation",
      title: "Krisp Isolation",
      vad_hears: "Cleaned audio",
      stt_hears: "The same cleaned audio",
      barge_in: "Background voices are removed",
      short_answers: "Can be clipped",
      best_for: "Noisy rooms",
    },
    {
      route: "krisp_split_path",
      title: "Krisp Split Path",
      vad_hears: "Cleaned audio",
      stt_hears: "Original microphone audio",
      barge_in: "Background voices do not open a turn",
      short_answers: "Kept",
      best_for: "Product calls",
    },
  ],
  pipelines: [
    {
      pipeline: "modular",
      title: "STT + LLM + TTS",
      shape: "Separate stages",
      why: "Lowest cost",
      cost: "About $0.03 to $0.08 for a 3-minute call",
    },
    {
      pipeline: "realtime",
      title: "Realtime API",
      shape: "Speech to speech",
      why: "Lowest latency",
      cost: "Higher than the modular pipeline",
    },
  ],
  budget: [{ path: "$0 demo", pay: "Nothing", estimate: "$0" }],
  plans: {
    modular: ["transport.input", "stt", "llm", "tts"],
    realtime: ["transport.input", "realtime"],
  },
};

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.includes("/api/feedback") ? { sessions: [] } : config;
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows the three isolation routes and the demo call", async () => {
  render(<App />);
  expect(await screen.findByRole("button", { name: /raw/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /krisp isolation/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /krisp split path/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /run \$0 demo call/i })).toBeEnabled();
  expect(screen.getByRole("button", { name: /start live webrtc call/i })).toBeDisabled();
  expect(screen.getByRole("columnheader", { name: /vad hears/i })).toBeInTheDocument();
});
