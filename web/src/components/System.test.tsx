import { render, screen } from "@testing-library/react";
import type { StudioConfig } from "../types";
import { SystemView } from "./System";

const config = {
  live_ready: false,
  openai_configured: true,
  krisp_cloud_configured: false,
  krisp_viva_configured: false,
  krisp_backend: "deterministic",
  default_route: "raw",
  default_pipeline: "modular",
  demo_pace_ms: 0,
  audio_stored: false,
  webrtc_ready: true,
  sqlite_ready: true,
  routes: [{ route: "raw", title: "Raw", vad_hears: "", stt_hears: "", barge_in: "", short_answers: "", best_for: "" }],
  pipelines: [],
  budget: [{ path: "$0 demo", pay: "Nothing", estimate: "$0" }],
  plans: { modular: ["stt", "llm", "tts"], realtime: ["realtime"] },
} satisfies StudioConfig;

it("shows provider readiness and the architecture layers", () => {
  render(<SystemView config={config} route="raw" pipeline="modular" />);
  expect(screen.getByRole("heading", { name: "Provider readiness" })).toBeInTheDocument();
  expect(screen.getByText("OpenAI Modular")).toBeInTheDocument();
  expect(screen.getByText("Privacy")).toBeInTheDocument();
  expect(screen.getByText(/domain/)).toBeInTheDocument();
  expect(screen.getByText("$0 demo")).toBeInTheDocument();
});