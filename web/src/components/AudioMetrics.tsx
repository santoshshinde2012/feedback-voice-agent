import { countersFrom } from "../feedback";
import type { FeedbackRecord } from "../types";

type MetricsProps = { report: FeedbackRecord } | { demo: ReturnType<typeof countersFrom> };

export function AudioMetrics(props: MetricsProps) {
  const { leaked, bargeIns, clipped, latency, latencyBasis } =
    "report" in props ? countersFrom(props.report.telemetry) : props.demo;
  // Only the scripted scenarios have ground truth for leakage and clipped words.
  const live = "report" in props && props.report.source === "live" ? props.report.telemetry : null;
  const latencyLabel = latencyBasis === "modeled" ? "Modeled" : latencyBasis === "measured" ? "Measured" : "Isolation";
  return (
    <dl className="metrics">
      {live ? (
        <>
          <div><dt>Caller turns</dt><dd>{live.caller_turns}</dd></div>
          <div><dt>Agent turns</dt><dd>{live.agent_turns}</dd></div>
          <div><dt>Input frames</dt><dd>{live.frames_in.toLocaleString()}</dd></div>
        </>
      ) : (
        <>
          <div><dt>Leaked words</dt><dd>{leaked}</dd></div>
          <div><dt>False barge-ins</dt><dd>{bargeIns}</dd></div>
          <div><dt>Clipped words</dt><dd>{clipped}</dd></div>
        </>
      )}
      <div><dt>{latencyLabel} latency</dt><dd>{latency.toFixed(1)} <small>ms</small></dd></div>
      {live && live.failover_to_raw && (
        <div className="raw-warning">
          <dt>Switched to raw audio</dt>
          <dd>Isolation stopped during the call. Background speech may be in the transcript.</dd>
        </div>
      )}
    </dl>
  );
}
