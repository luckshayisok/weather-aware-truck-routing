import { PlaceSearchError, findPlace } from "./places";
import type { PlanInput, PlanResponse, Place } from "./types";
import { WeatherError, type WeatherProgress, type WeatherRequest, fetchForecasts } from "./weather";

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

export type PlanProgress =
  | { stage: "places" }
  | { stage: "routes" }
  | { stage: "weather"; progress: WeatherProgress }
  | { stage: "scoring" };

async function resolvePlace(value: Place | string): Promise<Place> {
  return typeof value === "string" ? findPlace(value) : value;
}

/** Plans a trip in three steps:
 *  1. the server finds the routes and says which forecasts it needs,
 *  2. the browser fetches those forecasts from Open-Meteo,
 *  3. the server scores every checkpoint and the heatmap grid. */
export async function planTrip(
  input: PlanInput,
  onProgress: (p: PlanProgress) => void = () => {},
): Promise<PlanResponse> {
  try {
    let { origin, destination } = input;
    if (typeof origin === "string" || typeof destination === "string") {
      onProgress({ stage: "places" });
      [origin, destination] = await Promise.all([resolvePlace(origin), resolvePlace(destination)]);
    }

    onProgress({ stage: "routes" });
    const trip = await request<{ trip_id: string; weather: WeatherRequest }>("/api/trips", {
      method: "POST",
      body: JSON.stringify({ ...input, origin, destination }),
    });

    const forecasts = await fetchForecasts(trip.weather, (progress) => onProgress({ stage: "weather", progress }));

    onProgress({ stage: "scoring" });
    return await request<PlanResponse>(`/api/trips/${encodeURIComponent(trip.trip_id)}/assess`, {
      method: "POST",
      body: JSON.stringify({ forecasts }),
    });
  } catch (err) {
    if (err instanceof PlaceSearchError || err instanceof WeatherError) throw new ApiError(0, err.message);
    throw err;
  }
}
