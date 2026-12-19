import { Registry } from "./types";

export const API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export class ApiClientError extends Error {
  status: number;
  code: string;
  requestId?: string;
  retryAfterSeconds?: number;

  constructor(
    message: string,
    status: number,
    code = "REQUEST_FAILED",
    requestId?: string,
    retryAfterSeconds?: number
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export async function parseApiError(res: Response): Promise<ApiClientError> {
  const retryRaw = res.headers.get("Retry-After");
  const retryAfter = retryRaw ? parseInt(retryRaw, 10) : undefined;
  const headerReqId = res.headers.get("X-Request-Id") || undefined;

  try {
    const data = await res.json();
    if (data?.error?.message) {
      return new ApiClientError(
        String(data.error.message),
        res.status,
        String(data.error.code || "API_ERROR"),
        data.error.requestId || headerReqId,
        Number.isFinite(retryAfter) ? retryAfter : undefined
      );
    }
    if (typeof data?.detail === "string") {
      return new ApiClientError(data.detail, res.status, "API_ERROR", headerReqId, retryAfter);
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const first = data.detail[0];
      const msg = typeof first?.msg === "string" ? first.msg : "Invalid request parameters.";
      return new ApiClientError(msg, res.status, "VALIDATION_ERROR", headerReqId, retryAfter);
    }
  } catch {
    // Non-JSON error body (e.g., proxy 502/504 HTML)
  }

  if (res.status === 503) {
    return new ApiClientError(
      "Server is busy or waking up. Please retry in a few seconds.",
      503,
      "SERVICE_BUSY",
      headerReqId,
      retryAfter || 5
    );
  }
  if (res.status === 429) {
    return new ApiClientError(
      "Rate limit reached. Please wait a moment before trying again.",
      429,
      "RATE_LIMITED",
      headerReqId,
      retryAfter || 15
    );
  }
  return new ApiClientError(`Server returned HTTP ${res.status}.`, res.status, "HTTP_ERROR", headerReqId);
}

export async function fetchBackendState(signal?: AbortSignal): Promise<{
  ready: boolean;
  registry: Registry | null;
}> {
  const timeoutSignal = AbortSignal.timeout(5000);
  const combined = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal;

  const [readyRes, fmtRes] = await Promise.all([
    fetch(`${API_BASE}/health/ready`, { signal: combined, cache: "no-store" }),
    fetch(`${API_BASE}/api/formats`, { signal: combined }),
  ]);

  let registry: Registry | null = null;
  if (fmtRes.ok) {
    const data = await fmtRes.json();
    if (data && typeof data === "object" && data.formats && typeof data.formats === "object") {
      registry = data as Registry;
    }
  }

  if (!readyRes.ok) {
    return { ready: false, registry };
  }
  const readyJson = await readyRes.json().catch(() => null);
  const ready = readyJson?.status === "ready" || readyJson?.status === "ok";
  return { ready, registry };
}

export async function postFormDownload(
  path: string,
  formData: FormData,
  signal?: AbortSignal
): Promise<Response> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    body: formData,
    signal,
  });
  if (!res.ok) {
    throw await parseApiError(res);
  }
  return res;
}
