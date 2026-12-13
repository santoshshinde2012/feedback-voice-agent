import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { ErrorBoundary } from "./ErrorBoundary";

function Boom(): ReactElement {
  throw new Error("boom");
}

it("renders a recovery card instead of a blank screen", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(
    <ErrorBoundary>
      <Boom />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent(/hit a problem/i);
  expect(screen.getByRole("button", { name: "Reload" })).toBeEnabled();
});
