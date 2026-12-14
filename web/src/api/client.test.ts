import { copyText, fetchConfig, fetchSessionWhenSaved, savedPauses, startDemo, streamSession } from "./client";
import { ApiError } from "./http";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("turns an error envelope into ApiError", async () => {
  const signal = new AbortController().signal;
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify({ detail: "Too many requests." }), { status: 429 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchConfig(signal)).rejects.toBeInstanceOf(ApiError);
  await expect(fetchConfig(signal)).rejects.toMatchObject({ status: 429, message: "Too many requests." });
  expect(fetchMock).toHaveBeenCalledWith("/api/config", expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("bounds a stalled request and forwards caller cancellation before the deadline", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", (_path: string, { signal }: { signal: AbortSignal }) =>
    new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason))),
  );
  const user = new AbortController();
  const first = fetchConfig(user.signal);
  user.abort();
  await expect(first).rejects.toMatchObject({ name: "AbortError" });
  expect(vi.getTimerCount()).toBe(0);

  const second = fetchConfig();
  vi.advanceTimersByTime(15_000);
  await expect(second).rejects.toThrow(/too long to respond/);
  expect(vi.getTimerCount()).toBe(0);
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
});

it("handles split event delimiters and releases the stream on the terminal event", async () => {
  const cancel = vi.fn();
  const body = new ReadableStream({
    start(controller) {
      const encoder = new TextEncoder();
      controller.enqueue(encoder.encode(': keep-alive\r\n\r\ndata: {"kind":"done"}\r\n\r'));
      controller.enqueue(encoder.encode('\n'));
    },
    cancel,
  });
  vi.stubGlobal("fetch", async () => new Response(body));
  const onEvent = vi.fn();
  await streamSession("s-1", onEvent, new AbortController().signal);
  expect(onEvent).toHaveBeenCalledExactlyOnceWith({ kind: "done" });
  expect(cancel).toHaveBeenCalledOnce();
  expect(body.locked).toBe(false);
});

it("rejects an interrupted demo stream without claiming the report was saved", async () => {
  vi.stubGlobal("fetch", async () => new Response('data: {"kind":"turn"}\n\n'));
  await expect(streamSession("s-1", vi.fn(), new AbortController().signal)).rejects.toThrow(/ended early/);
});

it("cleans up sensitive text and reports failure when clipboard access is unavailable", async () => {
  vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn().mockRejectedValue(new Error("Denied")) } });
  await expect(copyText("Sample session notes")).resolves.toBe(false);
  expect(document.body.querySelector("textarea")).toBeNull();
});

it("waits long enough for a live call's report to be extracted", () => {
  const total = savedPauses.reduce((sum, pause) => sum + pause, 0);
  expect(total).toBeGreaterThanOrEqual(15000);
});
