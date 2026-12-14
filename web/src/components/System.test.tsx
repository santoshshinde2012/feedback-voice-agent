import { render, screen, within } from "@testing-library/react";
import type { StudioConfig } from "../types";
import { SystemView } from "./System";

const config = {
  live_ready: true,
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
  routes: [{
    route: "krisp_split_path",
    title: "Krisp Split Path",
    vad_hears: "Cleaned audio",
    stt_hears: "Original microphone audio",
    barge_in: "",
    short_answers: "",
    best_for: "",
  }],
  pipelines: [],
  budget: [{ path: "$0 demo", pay: "Nothing", estimate: "$0" }],
  plans: { modular: ["stt", "llm", "tts"], realtime: ["transport.input", "realtime", "transport.output"] },
} satisfies StudioConfig;

it("distinguishes local provider configuration from storage readiness", () => {
  const local = { ...config, krisp_backend: "viva", krisp_viva_configured: true };
  render(<SystemView config={local} route="krisp_split_path" pipeline="modular" />);

  expect(screen.getByText("Key set")).toBeVisible();
  expect(screen.getByText("Key missing")).toBeVisible();
  expect(screen.getByText("Model path set")).toBeVisible();
  expect(screen.getByText(/provider connections remain unverified/i)).toBeVisible();
  expect(screen.getByText("Ready").parentElement).toHaveTextContent("SQLite");
  expect(screen.getByText("$0 demo")).toBeVisible();
  expect(screen.getByText("Domain")).toBeVisible();
  expect(screen.getByText("Bootstrap")).toBeVisible();
});

it("shows the selected live audio path and changes stages with the pipeline", () => {
  const cloud = { ...config, krisp_backend: "cloud", krisp_cloud_configured: true };
  const { rerender } = render(<SystemView config={cloud} route="krisp_split_path" pipeline="realtime" />);

  expect(screen.getByText("Selected for live isolation").parentElement).toHaveTextContent("Krisp Cloud");
  expect(screen.getByText(/sends audio to OpenAI and Krisp Cloud/)).toBeVisible();
  expect(screen.getByText("Turn detection").parentElement).toHaveTextContent("Cleaned audio");
  expect(screen.getByText("Speech model").parentElement).toHaveTextContent("Original microphone audio");
  const steps = within(screen.getByRole("list", { name: "Pipeline stages" })).getAllByRole("listitem");
  expect(steps[1]).toHaveTextContent("Realtime model");

  rerender(<SystemView config={cloud} route="raw" pipeline="modular" />);
  expect(screen.getByText("Raw Mic")).toBeVisible();
  expect(screen.queryByText("Selected for live isolation")).toBeNull();
  expect(screen.queryByText(/sends audio to OpenAI and Krisp Cloud/)).toBeNull();
  expect(screen.queryByText("Realtime model")).toBeNull();
  expect(screen.getByText("Transcription")).toBeVisible();
});

it("reports unavailable storage and missing estimates without inventing prices", () => {
  const limited = { ...config, sqlite_ready: false, budget: [], plans: { modular: [], realtime: [] } };
  render(<SystemView config={limited} route="raw" pipeline="modular" />);
  expect(screen.getByText("Unavailable").parentElement).toHaveTextContent("SQLite");
  expect(screen.queryByText("Ready")).toBeNull();
  expect(screen.getByText("Cost estimates are unavailable.")).toBeVisible();
  expect(screen.getByText("Pipeline stages are unavailable.")).toBeVisible();
  expect(screen.queryByText(/\$0/)).toBeNull();
});
