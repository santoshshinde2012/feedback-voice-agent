export type RouteId = "raw" | "krisp_isolation" | "krisp_split_path";
export type PipelineId = "modular" | "realtime";

export interface RouteInfo {
  route: RouteId;
  title: string;
  vad_hears: string;
  stt_hears: string;
  barge_in: string;
  short_answers: string;
  best_for: string;
}

export interface PipelineInfo {
  pipeline: PipelineId;
  title: string;
  shape: string;
  why: string;
  cost: string;
}

export interface BudgetRow {
  path: string;
  pay: string;
  estimate: string;
}

export interface StudioConfig {
  live_ready: boolean;
  openai_configured: boolean;
  krisp_cloud_configured: boolean;
  krisp_viva_configured: boolean;
  krisp_backend: string;
  default_route: RouteId;
  default_pipeline: PipelineId;
  demo_pace_ms: number;
  routes: RouteInfo[];
  pipelines: PipelineInfo[];
  budget: BudgetRow[];
  plans: Record<PipelineId, string[]>;
  audio_stored: boolean;
}

export interface TranscriptTurn {
  turn_index: number;
  role: "caller" | "agent" | "bystander";
  text: string;
  leaked_background: string[];
  clipped_words: string[];
  false_barge_in: boolean;
  clipped: boolean;
  route: RouteId;
  pipeline_mode: PipelineId;
}

export interface Telemetry {
  leaked_background_words: number;
  false_barge_ins: number;
  clipped_words: number;
  caller_turns: number;
  agent_turns: number;
  bystander_turns: number;
  isolation_latency_ms: number;
  frames_in: number;
  frames_suppressed: number;
  route: RouteId;
  pipeline_mode: PipelineId;
  krisp_backend: string;
}

export interface FeedbackRecord {
  session_id: string;
  created_at: string;
  csat_score: number;
  sentiment: string;
  product_area: string;
  highlights: string[];
  pain_points: string[];
  action_items: string[];
  follow_up_permitted: boolean;
  summary: string;
  route_mode: RouteId;
  pipeline_mode: PipelineId;
  telemetry: Telemetry;
  transcript: TranscriptTurn[];
  source: "demo" | "live";
}

export interface StudioEvent {
  session_id: string;
  kind: string;
  payload: Record<string, unknown>;
}

export type SpanKind = "plain" | "leak" | "clip";

export interface TextSpan {
  text: string;
  kind: SpanKind;
}
