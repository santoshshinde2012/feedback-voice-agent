export function AudioMetrics({ leaked, bargeIns, clipped, latency, latencyBasis }: {
  leaked: number;
  bargeIns: number;
  clipped: number;
  latency: number;
  latencyBasis?: string;
}) {
  const latencyLabel = latencyBasis === "modeled" ? "Modeled" : latencyBasis === "measured" ? "Measured" : "Isolation";
  return (
    <dl className="metrics">
      <div><dt>Leaked words</dt><dd>{leaked}</dd></div>
      <div><dt>False barge-ins</dt><dd>{bargeIns}</dd></div>
      <div><dt>Clipped words</dt><dd>{clipped}</dd></div>
      <div><dt>{latencyLabel} latency</dt><dd>{latency.toFixed(1)} <small>ms</small></dd></div>
    </dl>
  );
}
