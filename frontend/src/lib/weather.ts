// Forecasts are fetched by the browser straight from Open-Meteo. Its free tier
// allows 600 locations a minute per IP address; a visitor has that budget to
// themselves, while a cloud server's shared IP is often already over it. The
// server says which cells and hours it needs and scores the results.

const OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast";
const BATCH_SIZE = 100;
const PARALLEL = 2;
const CACHE_MS = 30 * 60_000;
const MAX_WAIT_S = 65;

export interface WeatherRequest {
  points: [number, number][];
  params: Record<string, string>;
}

/** Open-Meteo's hourly block, passed to the server unchanged. */
export type Hourly = Record<string, (number | null)[]>;

export interface Forecast {
  lon: number;
  lat: number;
  hourly: Hourly;
}

export type WeatherProgress =
  | { kind: "fetching"; done: number; total: number }
  | { kind: "waiting"; seconds: number };

export class WeatherError extends Error {}

const cache = new Map<string, { at: number; hourly: Hourly }>();

function cacheKey([lon, lat]: [number, number], params: Record<string, string>): string {
  return `${lon.toFixed(1)},${lat.toFixed(1)}|${params.start_hour}|${params.end_hour}`;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Seconds until the rate-limit window resets, from Open-Meteo's headers. */
export function retryAfterSeconds(headers: Headers, nowMs = Date.now()): number {
  const after = Number(headers.get("retry-after"));
  if (Number.isFinite(after) && after > 0) return Math.ceil(after);
  const reset = Number(headers.get("x-ratelimit-reset"));
  if (Number.isFinite(reset) && reset > 0) return Math.max(1, Math.ceil(reset - nowMs / 1000));
  return 30;
}

async function fetchBatch(
  batch: [number, number][],
  params: Record<string, string>,
  onWait: (seconds: number) => void,
): Promise<Hourly[]> {
  const query = new URLSearchParams({
    ...params,
    latitude: batch.map(([, lat]) => lat.toFixed(1)).join(","),
    longitude: batch.map(([lon]) => lon.toFixed(1)).join(","),
  });
  for (let attempt = 1; ; attempt++) {
    let res: Response;
    try {
      res = await fetch(`${OPEN_METEO_URL}?${query}`);
    } catch {
      if (attempt < 3) {
        await sleep(800);
        continue;
      }
      throw new WeatherError("The weather service is unreachable. Check your connection and try again.");
    }
    if (res.status === 429 && attempt < 3) {
      // Over the per-minute budget: wait for the window to reset, then go on.
      const seconds = Math.min(MAX_WAIT_S, retryAfterSeconds(res.headers));
      onWait(seconds);
      await sleep(seconds * 1000);
      continue;
    }
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { reason?: string } | null;
      throw new WeatherError(`The weather service refused the request: ${body?.reason ?? res.status}.`);
    }
    const data = (await res.json()) as { hourly: Hourly } | { hourly: Hourly }[];
    const list = Array.isArray(data) ? data : [data];
    if (list.length !== batch.length) throw new WeatherError("The weather service returned an unexpected answer.");
    return list.map((d) => d.hourly);
  }
}

/** Forecasts for every requested cell, from cache where possible. */
export async function fetchForecasts(
  request: WeatherRequest,
  onProgress: (p: WeatherProgress) => void = () => {},
): Promise<Forecast[]> {
  const { points, params } = request;
  const now = Date.now();
  const result: Forecast[] = [];
  const missing: [number, number][] = [];
  for (const point of points) {
    const hit = cache.get(cacheKey(point, params));
    if (hit && now - hit.at < CACHE_MS) result.push({ lon: point[0], lat: point[1], hourly: hit.hourly });
    else missing.push(point);
  }

  const batches: [number, number][][] = [];
  for (let i = 0; i < missing.length; i += BATCH_SIZE) batches.push(missing.slice(i, i + BATCH_SIZE));
  let done = 0;
  onProgress({ kind: "fetching", done, total: missing.length });

  let next = 0;
  async function worker() {
    while (next < batches.length) {
      const batch = batches[next++]!;
      const hourlies = await fetchBatch(batch, params, (seconds) => onProgress({ kind: "waiting", seconds }));
      batch.forEach((point, i) => {
        const hourly = hourlies[i]!;
        cache.set(cacheKey(point, params), { at: Date.now(), hourly });
        result.push({ lon: point[0], lat: point[1], hourly });
      });
      done += batch.length;
      onProgress({ kind: "fetching", done, total: missing.length });
    }
  }
  await Promise.all(Array.from({ length: Math.min(PARALLEL, batches.length) }, worker));
  return result;
}
