export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Bound both the initial request and body read, while keeping caller cancellation independent.
  const controller = new AbortController();
  const cancel = () => controller.abort(init.signal?.reason);
  init.signal?.throwIfAborted();
  init.signal?.addEventListener("abort", cancel, { once: true });
  const timeout = window.setTimeout(() => controller.abort(new Error("The server took too long to respond.")), 15_000);
  try {
    const response = await fetch(path, { ...init, signal: controller.signal });
    if (!response.ok) {
      throw new ApiError(await readError(response), response.status);
    }
    return (await response.json()) as T;
  } catch (error) {
    controller.signal.throwIfAborted();
    throw error;
  } finally {
    window.clearTimeout(timeout);
    init.signal?.removeEventListener("abort", cancel);
  }
}

async function readError(response: Response): Promise<string> {
  const fallback = response.statusText || `Request failed (HTTP ${response.status}).`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    return typeof body.detail === "string" && body.detail ? body.detail : fallback;
  } catch {
    return fallback;
  }
}
