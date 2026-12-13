import { fetchConfig } from "./client";
import { ApiError } from "./http";

it("turns an error envelope into ApiError and forwards the abort signal", async () => {
  const signal = new AbortController().signal;
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify({ detail: "Too many requests." }), { status: 429 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchConfig(signal)).rejects.toBeInstanceOf(ApiError);
  await expect(fetchConfig(signal)).rejects.toMatchObject({ status: 429, message: "Too many requests." });
  expect(fetchMock).toHaveBeenCalledWith("/api/config", expect.objectContaining({ signal }));
  vi.unstubAllGlobals();
});
