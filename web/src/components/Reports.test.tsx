import { fireEvent, render, screen } from "@testing-library/react";
import type { FeedbackRecord } from "../types";
import { Reports } from "./Reports";
import { demoRecord as record } from "../test-fixtures";

function props() {
  return {
    records: [record],
    stats: { total_calls: 1, average_csat: 4, positive_sentiment_pct: 0, barge_ins_prevented: 1 },
    selectedId: record.session_id,
    onSelect: vi.fn(),
    onOpenStudio: vi.fn(),
    notify: vi.fn(),
    query: { route: "", pipeline: "", sentiment: "", q: "" },
    onQuery: vi.fn(),
  };
}

it("shows the report widgets and the selected session", () => {
  render(<Reports {...props()} />);
  expect(screen.getByRole("heading", { name: "Total Sessions" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "login" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /login.*Demo/i })).toBeChecked();
  expect(screen.getByRole("time")).toHaveAttribute("datetime", record.created_at);
  expect(screen.getByRole("button", { name: "Reset" })).toBeEnabled();
  expect(screen.getByRole("link", { name: /export csv/i })).toHaveAttribute("href", "/api/sessions/export.csv");
});

it("combines a typed keyword and filters, and only exports the applied results", () => {
  const initial = props();
  const { rerender } = render(<Reports {...initial} />);
  const input = screen.getByRole("searchbox", { name: "Search feedback" });
  fireEvent.change(input, { target: { value: "  login & pin  " } });
  expect(screen.queryByRole("link", { name: "Export CSV" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Export CSV" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Filter by sentiment"), { target: { value: "mixed" } });
  const query = { ...initial.query, sentiment: "mixed", q: "login & pin" };
  expect(initial.onQuery).toHaveBeenCalledWith(query);
  rerender(<Reports {...initial} query={query} />);
  const filters = screen.getByRole("button", { name: "Filters (1)" });
  fireEvent.click(filters);
  expect(filters).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("link", { name: "Export CSV" })).toHaveAttribute(
    "href", "/api/sessions/export.csv?sentiment=mixed&q=login+%26+pin",
  );
  fireEvent.change(input, { target: { value: "" } });
  expect(initial.onQuery).toHaveBeenLastCalledWith({ ...query, q: "" });
  fireEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(initial.onQuery).toHaveBeenLastCalledWith(initial.query);
  expect(input).toHaveFocus();
  expect(filters).toHaveAttribute("aria-expanded", "false");
});

it("distinguishes loading, unavailable and unmatched reports without showing stale downloads", () => {
  const filtered = { ...props(), records: [], query: { ...props().query, q: "transfer" } };
  const { rerender } = render(<Reports {...filtered} loading />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading reports");
  rerender(<Reports {...filtered} failed />);
  expect(screen.getByRole("status")).toHaveTextContent("Reports unavailable");
  rerender(<Reports {...filtered} />);
  expect(screen.getByRole("status")).toHaveTextContent("No matching sessions");
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(screen.queryByText("Select a session")).not.toBeInTheDocument();
  expect(screen.getByRole("searchbox")).toHaveValue("transfer");
  rerender(<Reports {...filtered} query={props().query} />);
  expect(screen.getByRole("searchbox")).toHaveValue("");
});

it("groups session choices and closes the previous transcript when the selection changes", () => {
  const next = {
    ...record,
    session_id: "another",
    product_area: "checkout",
    pipeline_mode: "realtime",
    source: "live",
    telemetry: { ...record.telemetry, pipeline_mode: "realtime", failover_to_raw: true, failover_reason: "timeout" },
  } satisfies FeedbackRecord;
  const initial = { ...props(), records: [record, next] };
  const { rerender } = render(<Reports {...initial} />);
  const [first, second] = screen.getAllByRole("radio") as HTMLInputElement[];
  expect(first.name).toBeTruthy();
  expect(second.name).toBe(first.name);
  fireEvent.click(screen.getByRole("button", { name: "Show transcript" }));
  expect(screen.getByRole("button", { name: "Hide transcript" })).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(second);
  expect(initial.onSelect).toHaveBeenCalledWith(next.session_id);
  rerender(<Reports {...initial} selectedId={next.session_id} />);
  expect(second).toBeChecked();
  expect(first).not.toBeChecked();
  expect(screen.getByRole("button", { name: "Show transcript" })).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByText("Live · OpenAI Realtime · Krisp Split Path")).toBeVisible();
  expect(screen.getByText("Switched to raw audio")).toBeVisible();
  expect(screen.getByText("Caller turns")).toBeVisible();
  expect(screen.queryByText("False barge-ins")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Download MD report" })).toHaveAttribute("href", "/api/feedback/another/export.md");
  expect(screen.getByRole("link", { name: "Download JSON report" })).toHaveAttribute("href", "/api/feedback/another/export.json");
});
