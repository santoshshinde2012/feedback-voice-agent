import { fireEvent, render, screen } from "@testing-library/react";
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
  expect(screen.getByRole("button", { name: "$0 Demo" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /run \$0 demo call/i })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Noisy Café" })).toBeEnabled();
  expect(screen.getByRole("status")).toHaveTextContent("Idle");
});

it("starts in live mode when the providers are ready and keeps a manual demo choice", () => {
  const liveConfig = {
    ...config,
    live_ready: true,
    openai_configured: true,
    krisp_backend: "cloud",
    krisp_cloud_configured: true,
  } satisfies StudioConfig;
  const props = {
    route: "krisp_split_path" as const,
    pipeline: "realtime" as const,
    onRoute: () => undefined,
    onPipeline: () => undefined,
    onSaved: () => undefined,
    notify: () => undefined,
  };
  const view = render(<Studio config={liveConfig} {...props} />);
  expect(screen.getByRole("button", { name: "Live Mic" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /start live call/i })).toBeEnabled();
  expect(screen.queryByRole("group", { name: "Guided demo scenarios" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "$0 Demo" }));
  expect(screen.getByRole("group", { name: "Guided demo scenarios" })).toBeVisible();
  expect(screen.getByRole("button", { name: "$0 Demo" })).toHaveAttribute("aria-pressed", "true");
  view.rerender(<Studio config={{ ...liveConfig }} {...props} />);
  expect(screen.getByRole("button", { name: "$0 Demo" })).toHaveAttribute("aria-pressed", "true");
});
