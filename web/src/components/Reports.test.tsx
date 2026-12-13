import { render, screen } from "@testing-library/react";
import type { FeedbackRecord } from "../types";
import { Reports } from "./Reports";

const record = {
  session_id: "abc12345-rest",
  created_at: "t0",
  csat_score: 4,
  sentiment: "mixed",
  product_area: "login",
  highlights: ["The transfer flow is smooth."],
  pain_points: ["The login screen freezes."],
  action_items: ["Reproduce the login failure."],
  follow_up_permitted: true,
  summary: "Login freezes after fingerprint.",
  route_mode: "krisp_split_path",
  pipeline_mode: "modular",
  telemetry: {
    leaked_background_words: 1,
    false_barge_ins: 0,
    clipped_words: 0,
    caller_turns: 1,
    agent_turns: 1,
    bystander_turns: 0,
    isolation_latency_ms: 18,
    frames_in: 1,
    frames_suppressed: 1,
    failover_to_raw: false,
    failover_reason: "",
    route: "krisp_split_path",
    pipeline_mode: "modular",
    krisp_backend: "deterministic",
  },
  transcript: [],
  source: "demo",
} satisfies FeedbackRecord;

it("shows the report widgets and the selected session", () => {
  render(
    <Reports
      records={[record]}
      stats={{ total_calls: 1, average_csat: 4, positive_sentiment_pct: 0, barge_ins_prevented: 1 }}
      selectedId={record.session_id}
      onSelect={() => undefined}
      onOpenStudio={() => undefined}
      notify={() => undefined}
      query={{ route: "", pipeline: "", sentiment: "", q: "" }}
      onQuery={() => undefined}
    />,
  );
  expect(screen.getByRole("heading", { name: "Total Sessions" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "login" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /login/i })).toHaveClass("on");
  expect(screen.getByRole("button", { name: "Reset" })).toBeEnabled();
  expect(screen.getByRole("link", { name: /export csv/i })).toHaveAttribute("href", "/api/sessions/export.csv");
});
