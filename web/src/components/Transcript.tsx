import { decorateTurn } from "../highlight";
import type { TranscriptTurn } from "../types";

export function Transcript({ turns }: { turns: TranscriptTurn[] }) {
  if (turns.length === 0) {
    return <p className="empty">Turns show up here as the call moves.</p>;
  }
  return (
    <ol className="turns">
      {turns.map((turn) => {
        const spans = decorateTurn(turn.text, turn.leaked_background, turn.clipped_words);
        return (
          <li key={turn.turn_index} className={`turn turn-${turn.role}`}>
            <div className="turn-meta">
              <span className="role">{turn.role}</span>
              {turn.false_barge_in ? <span className="badge barge">False barge-in</span> : null}
              {turn.clipped ? <span className="badge clip">Clipped</span> : null}
              {turn.leaked_background.length > 0 ? (
                <span className="badge leak">Bystander noise</span>
              ) : null}
            </div>
            <p>
              {spans.map((span, index) =>
                span.kind === "plain" ? (
                  <span key={index}>{span.text}</span>
                ) : (
                  <mark key={index} className={span.kind}>
                    {span.text}
                  </mark>
                ),
              )}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

export function Counters({
  leaked,
  bargeIns,
  clipped,
  turns,
}: {
  leaked: number;
  bargeIns: number;
  clipped: number;
  turns: number;
}) {
  const items = [
    ["Leaked words", leaked],
    ["False barge-ins", bargeIns],
    ["Clipped words", clipped],
    ["Turns", turns],
  ] as const;
  return (
    <dl className="counters">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
