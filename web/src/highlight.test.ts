import { decorateTurn } from "./highlight";

describe("decorateTurn", () => {
  it("marks leaked bystander words and clipped words", () => {
    const spans = decorateTurn(
      "The login screen freezes. Order 4821 is ready Four.",
      ["Order 4821 is ready"],
      ["Four."],
    );
    expect(spans.map((span) => span.kind)).toEqual(["plain", "leak", "plain", "clip"]);
    expect(spans.find((span) => span.kind === "leak")?.text).toBe("Order 4821 is ready");
    expect(spans.find((span) => span.kind === "clip")?.text).toBe("Four.");
  });

  it("returns the whole line when nothing was leaked or clipped", () => {
    expect(decorateTurn("The transfer flow is smooth.", [], [])).toEqual([
      { text: "The transfer flow is smooth.", kind: "plain" },
    ]);
  });
});
