import type { HeatmapResponse, PlanInput, PlanResponse, Place } from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "";

/** An API failure with a message fit to show the user, plus field errors
 * from DRF validation (keyed by request field name) when there are any. */
export class ApiError extends Error {
  readonly status: number;
  readonly fields: Record<string, string>;

  constructor(status: number, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

function firstMessage(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return firstMessage(value[0]);
  return null;
}

async function toError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* not JSON: fall through to the generic messages */
  }
  if (res.status === 429) {
    return new ApiError(429, "Too many plans in a short time. Wait a minute and try again.");
  }
  if (body && typeof body === "object") {
    const record = body as Record<string, unknown>;
    if (typeof record.error === "string") return new ApiError(res.status, record.error);
    if (typeof record.detail === "string") return new ApiError(res.status, record.detail);
    const fields: Record<string, string> = {};
    for (const [key, value] of Object.entries(record)) {
      const msg = firstMessage(value);
      if (msg) fields[key] = msg;
    }
    const general = fields.non_field_errors;
    if (general || Object.keys(fields).length) {
      return new ApiError(res.status, general ?? "Check the highlighted fields.", fields);
    }
  }
  return new ApiError(res.status, `The server returned an error (${res.status}). Try again.`);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

export function searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]> {
  return request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(query)}`, {
    signal,
  }).then((r) => r.results);
}

export function planTrip(input: PlanInput): Promise<PlanResponse> {
  return request<PlanResponse>("/api/plan", { method: "POST", body: JSON.stringify(input) });
}

export function fetchHeatmap(corridorId: string, signal?: AbortSignal): Promise<HeatmapResponse> {
  return request<HeatmapResponse>(`/api/heatmap/${encodeURIComponent(corridorId)}`, { signal });
}
