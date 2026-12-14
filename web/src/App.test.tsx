import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { App } from "./App";
import { useWorkspace } from "./hooks/useWorkspace";
import { demoRecord } from "./test-fixtures";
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
  webrtc_ready: true,
  sqlite_ready: true,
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
    { pipeline: "modular", title: "STT + LLM + TTS", shape: "Separate stages", why: "Lowest cost", cost: "About $0.03 to $0.08" },
    { pipeline: "realtime", title: "Realtime API", shape: "Speech to speech", why: "Lowest latency", cost: "Higher" },
  ],
  budget: [],
  plans: { modular: ["transport.input", "stt", "llm", "tts"], realtime: ["transport.input", "realtime"] },
};

beforeEach(() => {
  window.history.replaceState({}, "", "/");
  localStorage.clear();
  document.documentElement.dataset.theme = "light";
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url.includes("/api/feedback/stats")
        ? { total_calls: 0, average_csat: 0, positive_sentiment_pct: 0, barge_ins_prevented: 0 }
        : url.includes("/api/feedback")
          ? { sessions: [] }
          : config;
      return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows the feedback studio, demo call, and theme toggle", async () => {
  render(<App />);
  expect(await screen.findByRole("button", { name: "Krisp Split Path" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Krisp Isolation" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Raw Mic" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /run \$0 demo call/i })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Noisy Café" })).toBeEnabled();
  expect(screen.getByRole("status", { name: /system readiness/i })).toHaveTextContent(/demo mode/i);
  fireEvent.click(screen.getByRole("button", { name: /dark theme/i }));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("feedback-studio-theme")).toBe("dark");
});

it("initializes the route and pipeline from server configuration", async () => {
  vi.mocked(fetch).mockImplementationOnce(async () => Response.json({
    ...config,
    default_route: "raw",
    default_pipeline: "realtime",
  }));
  render(<App />);
  expect(await screen.findByRole("button", { name: "Raw Mic" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "OpenAI Realtime" })).toHaveAttribute("aria-pressed", "true");
});

it("retries a failed first load without a page reload", async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new Error("Server unavailable"));
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Server unavailable");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Raw Mic" })).toBeEnabled();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("keeps configuration on a failed refresh and never mixes results across report filters", async () => {
  vi.mocked(fetch).mockImplementationOnce(async () => Response.json(config))
    .mockImplementationOnce(async () => Response.json({ sessions: [{ session_id: "one" }] }));
  const { result } = renderHook(useWorkspace);
  await waitFor(() => expect(result.current.records).toHaveLength(1));

  vi.mocked(fetch).mockRejectedValueOnce(new Error("Disconnected"));
  act(() => result.current.setQuery({ ...result.current.query, q: "another session" }));
  await waitFor(() => expect(result.current.error).toBe("Disconnected"));
  expect(result.current.config).toEqual(config);
  expect(result.current.records).toEqual([]);
  expect(result.current.query.q).toBe("another session");

  act(() => result.current.reload());
  await waitFor(() => expect(result.current.loadingReports).toBe(false));
  expect(result.current.error).toBe("");
  expect(result.current.records).toEqual([]);
});

it("keeps the workspace in sync with browser history", async () => {
  render(<App />);
  expect(await screen.findByRole("button", { name: "Raw Mic" })).toBeInTheDocument();
  window.history.replaceState({}, "", "/reports");
  fireEvent(window, new PopStateEvent("popstate"));
  expect(screen.getByText("No sessions yet")).toBeInTheDocument();
  window.history.replaceState({}, "", "/");
  fireEvent(window, new PopStateEvent("popstate"));
  expect(screen.getByRole("button", { name: "Raw Mic" })).toBeInTheDocument();
});

it("labels collapsed navigation and marks the current workspace", async () => {
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Collapse sidebar" }));
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeEnabled();
  const reports = screen.getByRole("button", { name: "Feedback Reports" });
  fireEvent.click(reports);
  expect(reports).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("heading", { level: 1, name: "Feedback Reports" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Voice Studio" }));
  expect(reports).not.toHaveAttribute("aria-current");
});

it("returns keyboard focus when the navigation drawer closes", async () => {
  render(<App />);
  const menu = await screen.findByRole("button", { name: "Open navigation" });
  fireEvent.click(menu);
  expect(screen.getByRole("button", { name: "Close navigation" })).toHaveFocus();
  expect(screen.getByRole("main")).toHaveAttribute("inert");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(menu).toHaveFocus();
  expect(screen.getByRole("main")).not.toHaveAttribute("inert");
});

it("keeps a demo free across route changes, navigation and a new session", async () => {
  const defaults = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    if (input === "/api/config") return Response.json({ ...config, live_ready: true, openai_configured: true });
    return defaults(input, init);
  });
  render(<App />);
  const button = (name: string) => screen.getByRole("button", { name });
  await screen.findByRole("button", { name: "$0 Demo" });
  fireEvent.click(button("Raw Mic"));
  expect(button("$0 Demo")).toHaveAttribute("aria-pressed", "true");
  expect(screen.getAllByText("Original audio")).toHaveLength(2);
  fireEvent.click(button("Feedback Reports"));
  fireEvent.click(button("New Session"));
  expect(button("Run $0 Demo Call")).toBeEnabled();
  fireEvent.click(button("Live Mic"));
  expect(button("Start Live Call")).toBeEnabled();
  fireEvent.click(button("Krisp Isolation"));
  expect(button("Start Live Call")).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("Raw Mic");
  expect(screen.getAllByText("Cleaned audio")).toHaveLength(2);
  fireEvent.click(button("$0 Demo"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  await waitFor(() => expect(button("Run $0 Demo Call")).toBeEnabled());
});

it("preserves recent sessions during search and opens the newly saved report despite an earlier filter", async () => {
  const older = { ...demoRecord, session_id: "older", product_area: "checkout" };
  const reports = [older];
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = String(input);
    if (url === "/api/config") return Response.json(config);
    if (url === "/api/feedback/stats") return Response.json({
      total_calls: reports.length, average_csat: 4, positive_sentiment_pct: 0, barge_ins_prevented: 0,
    });
    if (url.startsWith("/api/feedback?")) {
      return Response.json({ sessions: url.includes("q=") ? [] : reports });
    }
    if (url === "/api/demo/sessions") return Response.json({ session_id: demoRecord.session_id, status: "running" });
    if (url.endsWith("/events")) return new Response('event: done\ndata: {"kind":"done","payload":{}}\n\n');
    if (url === "/api/feedback/" + demoRecord.session_id) {
      reports.unshift(demoRecord);
      return Response.json(demoRecord);
    }
    throw new Error("Unexpected request " + url);
  });
  render(<App />);
  const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  fireEvent.click(await screen.findByRole("button", { name: "Feedback Reports" }));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "unmatched" } });
  click("Search");
  await screen.findByText("No matching sessions");
  expect(screen.getByRole("button", { name: /checkout/i })).toBeEnabled();
  click("Voice Studio");
  click("Noisy Café");
  const view = await screen.findByRole("button", { name: "View report" });
  expect(screen.getByText(demoRecord.summary)).toBeVisible();
  click("Raw Mic");
  expect(screen.queryByText(demoRecord.summary)).not.toBeInTheDocument();
  expect(view).toHaveTextContent("Last report");
  fireEvent.click(view);
  expect(await screen.findByRole("radio", { name: /login/i })).toBeChecked();
  expect(screen.getByRole("searchbox")).toHaveValue("");
  expect(screen.getByRole("button", { name: /login/i })).toHaveAttribute("aria-current", "true");
});
