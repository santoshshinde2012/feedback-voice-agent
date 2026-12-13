import type { TextSpan } from "./types";

/** Mark leaked bystander phrases and clipped words inside one turn. */
export function decorateTurn(text: string, leaked: string[], clipped: string[]): TextSpan[] {
  const marks = [
    ...leaked.filter(Boolean).map((phrase) => ({ phrase, kind: "leak" as const })),
    ...clipped.filter(Boolean).map((phrase) => ({ phrase, kind: "clip" as const })),
  ].sort((a, b) => b.phrase.length - a.phrase.length);
  if (marks.length === 0 || text.length === 0) {
    return [{ text, kind: "plain" }];
  }
  const spans: TextSpan[] = [];
  let cursor = 0;
  const lower = text.toLowerCase();
  while (cursor < text.length) {
    let foundAt = -1;
    let found: (typeof marks)[number] | undefined;
    for (const mark of marks) {
      const at = lower.indexOf(mark.phrase.toLowerCase(), cursor);
      if (at >= 0 && (foundAt < 0 || at < foundAt)) {
        foundAt = at;
        found = mark;
      }
    }
    if (foundAt < 0 || !found) {
      spans.push({ text: text.slice(cursor), kind: "plain" });
      break;
    }
    if (foundAt > cursor) {
      spans.push({ text: text.slice(cursor, foundAt), kind: "plain" });
    }
    spans.push({ text: text.slice(foundAt, foundAt + found.phrase.length), kind: found.kind });
    cursor = foundAt + found.phrase.length;
  }
  return spans.filter((span) => span.text.length > 0);
}
