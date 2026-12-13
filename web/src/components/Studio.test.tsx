import { render, screen } from "@testing-library/react";
import type { StudioConfig } from "../types";
import { Studio } from "./Studio";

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

it("shows the voice session controls", () => {
  render(
    <Studio
      config={config}
      route="krisp_split_path"
      pipeline="modular"
      onRoute={() => undefined}
      onPipeline={() => undefined}
      onSaved={() => undefined}
      notify={() => undefined}
    />,
  );
  expect(screen.getByRole("button", { name: "Krisp Split Path" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /run \$0 demo call/i })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Noisy Café" })).toBeEnabled();
  expect(screen.getByRole("status")).toHaveTextContent("Idle");
});
