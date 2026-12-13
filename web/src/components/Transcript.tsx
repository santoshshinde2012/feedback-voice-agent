import { decorateTurn } from "../highlight";
import type { TranscriptTurn } from "../types";

export function Transcript({ turns, receivedAt }: { turns: TranscriptTurn[]; receivedAt?: Record<number, string> }) {
  if (turns.length === 0) {
    return <p className="empty-copy">The conversation appears here, one turn at a time.</p>;
  }
  return (
    <ol className="bubbles" aria-label="Transcript">
      {turns.map((turn) => {
        const spans = decorateTurn(turn.text, turn.leaked_background, turn.clipped_words);
        const filtered = turn.leaked_background.length > 0 && !turn.false_barge_in && turn.route !== "raw";
        return (
          <li key={turn.turn_index} className={`bubble bubble-${turn.role}`}>
            <span className="avatar" aria-hidden="true">{initial(turn.role)}</span>
            <div>
              <header>
                <strong>{labelRole(turn.role)}</strong>
                <time>{receivedAt?.[turn.turn_index] ?? `Turn ${turn.turn_index + 1}`}</time>
                {turn.false_barge_in ? <em className="tag tag-danger">False barge-in</em> : null}
                {turn.clipped ? <em className="tag tag-warn">Clipped</em> : null}
                {filtered ? <em className="tag tag-ok">Bystander filtered by Krisp</em> : null}
                {turn.leaked_background.length > 0 && !filtered ? <em className="tag tag-warn">Bystander</em> : null}
              </header>
              <p>
                {spans.map((span, index) =>
                  span.kind === "plain" ? (
                    <span key={index}>{span.text}</span>
                  ) : (
                    <mark key={index} className={span.kind}>{span.text}</mark>
                  ),
                )}
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function initial(role: TranscriptTurn["role"]): string {
  if (role === "agent") return "A";
  if (role === "bystander") return "B";
  return "C";
}

function labelRole(role: TranscriptTurn["role"]): string {
  if (role === "agent") return "Agent";
  if (role === "bystander") return "Bystander";
  return "Caller";
}
