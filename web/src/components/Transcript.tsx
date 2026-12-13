import { decorateTurn } from "../highlight";
import type { TranscriptTurn } from "../types";

export function Transcript({ turns }: { turns: TranscriptTurn[] }) {
  if (turns.length === 0) {
    return <p className="muted">The transcript appears here as each turn finishes.</p>;
  }
  return (
    <ol className="bubbles" aria-label="Transcript">
      {turns.map((turn) => {
        const spans = decorateTurn(turn.text, turn.leaked_background, turn.clipped_words);
        return (
          <li key={turn.turn_index} className={`bubble bubble-${turn.role}`}>
            <div className="bubble-meta">
              <span>{labelRole(turn.role)}</span>
              {turn.false_barge_in ? <em className="tag tag-rose">False barge-in</em> : null}
              {turn.clipped ? <em className="tag tag-amber">Clipped</em> : null}
              {turn.leaked_background.length > 0 ? <em className="tag tag-amber">Bystander</em> : null}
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

function labelRole(role: TranscriptTurn["role"]): string {
  if (role === "agent") return "Agent";
  if (role === "bystander") return "Bystander";
  return "Caller";
}
