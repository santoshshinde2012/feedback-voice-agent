import type { FeedbackRecord, RouteId, Telemetry } from "./types";

export function reportMarkdown(record: FeedbackRecord): string {
  const pains = record.pain_points.map((item) => `- ${item}`).join("\n");
  const actions = record.action_items.map((item) => `- ${item}`).join("\n");
  return `# ${record.product_area}\n\n${record.summary}\n\n## Pain points\n${pains}\n\n## Follow-up actions\n${actions}\n`;
}

export function labelRoute(route: RouteId): string {
  if (route === "krisp_isolation") return "Krisp Isolation";
  if (route === "krisp_split_path") return "Krisp Split Path";
  return "Raw Mic";
}

export function countersFrom(telemetry: Telemetry) {
  return {
    leaked: telemetry.leaked_background_words,
    bargeIns: telemetry.false_barge_ins,
    clipped: telemetry.clipped_words,
    turns: telemetry.caller_turns + telemetry.agent_turns + telemetry.bystander_turns,
    latency: telemetry.isolation_latency_ms,
    latencyBasis: telemetry.isolation_latency_basis ?? "",
  };
}
