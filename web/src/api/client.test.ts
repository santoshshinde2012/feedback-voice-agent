import { fetchConfig, fetchSessionWhenSaved, savedPauses, startDemo } from "./client";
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

it("sends the scenario id with the demo request", async () => {
  const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => {
    return new Response(JSON.stringify({ session_id: "s-1" }), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  await expect(startDemo({ route: "raw", pipeline: "modular", paceMs: 0, scenarioId: "quiet_checkout" })).resolves.toEqual({
    sessionId: "s-1",
  });
  const body = JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body));
  expect(body.scenario_id).toBe("quiet_checkout");
  expect(body.route).toBe("raw");
  vi.unstubAllGlobals();
});

it("retries a session read while the report is still saving", async () => {
  const record = { session_id: "live-1", csat_score: 5 };
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "No feedback for that session." }), { status: 404 }))
    .mockResolvedValueOnce(new Response(JSON.stringify(record), { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchSessionWhenSaved("live-1", undefined, [0, 0])).resolves.toMatchObject(record);
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(String(fetchMock.mock.calls[0]?.[0])).toBe("/api/sessions/live-1");
  vi.unstubAllGlobals();
});

it("waits long enough for a live call's report to be extracted", () => {
  const total = savedPauses.reduce((sum, pause) => sum + pause, 0);
  expect(total).toBeGreaterThanOrEqual(15000);
});
