import { MessagesSquare } from "lucide-react";
import { useEffect, useRef } from "react";
import { decorateTurn } from "../highlight";
import type { TranscriptTurn } from "../types";

export function Transcript({ turns, receivedAt }: { turns: TranscriptTurn[]; receivedAt?: Record<number, string> }) {
  const list = useRef<HTMLOListElement>(null);
  const following = useRef(true);
  useEffect(() => {
    if (!turns.length) following.current = true;
    if (receivedAt && list.current && following.current) list.current.scrollTop = list.current.scrollHeight;
  }, [turns, receivedAt]);

  if (turns.length === 0) {
    return (
      <div className="empty-copy">
        <MessagesSquare size={28} />
        <strong>Waiting for conversation</strong>
        <p>Each turn will appear here as the call progresses.</p>
      </div>
    );
  }
  return (
    <ol
      className="bubbles"
      aria-label="Transcript"
      ref={list}
      tabIndex={receivedAt ? 0 : undefined}
      aria-live={receivedAt ? "polite" : undefined}
      aria-relevant="additions"
      onScroll={({ currentTarget }) => {
        following.current = currentTarget.scrollHeight - currentTarget.clientHeight - currentTarget.scrollTop < 32;
        currentTarget.classList.toggle("scrolled", currentTarget.scrollTop > 8);
      }}
    >
      {turns.map((turn) => {
        const spans = decorateTurn(turn.text, turn.leaked_background, turn.clipped_words);
        return (
          <li key={turn.turn_index} className={`bubble bubble-${turn.role}`}>
            <span className="avatar" aria-hidden="true">{initial(turn.role)}</span>
            <div>
              <header>
                <strong>{labelRole(turn.role)}</strong>
                <span className="turn-time">{receivedAt?.[turn.turn_index] ?? `Turn ${turn.turn_index + 1}`}</span>
                {turn.false_barge_in ? <em className="tag tag-danger">False barge-in</em> : null}
                {turn.clipped ? <em className="tag tag-warn">Clipped</em> : null}
                {turn.leaked_background.length > 0 && turn.role !== "bystander" ? <em className="tag tag-warn">Background speech</em> : null}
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
