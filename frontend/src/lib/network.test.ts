import { afterEach, describe, expect, it, vi } from "vitest";
import { placeLabel, toPlaces } from "./places";
import { fetchForecasts, retryAfterSeconds } from "./weather";

afterEach(() => vi.unstubAllGlobals());

describe("places", () => {
  it("builds labels without repeated parts", () => {
    expect(placeLabel({ name: "Dallas", city: "Dallas", state: "Texas", country: "United States" })).toBe(
      "Dallas, Texas, United States",
    );
  });

  it("drops duplicate labels and keeps coordinates", () => {
    const f = (name: string, lon: number) => ({ geometry: { coordinates: [lon, 30] as [number, number] }, properties: { name } });
    expect(toPlaces([f("A", 1), f("A", 2), f("B", 3)])).toEqual([
      { label: "A", lon: 1, lat: 30 },
      { label: "B", lon: 3, lat: 30 },
    ]);
  });
});

describe("weather", () => {
  it("reads the wait from Retry-After or the rate-limit reset time", () => {
    expect(retryAfterSeconds(new Headers({ "retry-after": "12" }))).toBe(12);
    expect(retryAfterSeconds(new Headers({ "x-ratelimit-reset": "1030" }), 1_000_000)).toBe(30);
    expect(retryAfterSeconds(new Headers())).toBe(30);
  });

  it("fetches in batches of 100, in request order, and caches the results", async () => {
    const hourly = (lat: string) => ({ time: [0], wind_speed_10m: [Number(lat)], wind_gusts_10m: [0], rain: [0], showers: [0], snowfall: [0] });
    const fetchMock = vi.fn(async (url: string) => {
      const lats = new URL(url).searchParams.get("latitude")!.split(",");
      return new Response(JSON.stringify(lats.map((lat) => ({ hourly: hourly(lat) }))));
    });
    vi.stubGlobal("fetch", fetchMock);

    const points = Array.from({ length: 150 }, (_, i) => [-100, 30 + i * 0.1] as [number, number]);
    const request = { points, params: { start_hour: "2026-12-14T00:00", end_hour: "2026-12-16T00:00" } };
    const progress: number[] = [];
    const out = await fetchForecasts(request, (p) => p.kind === "fetching" && progress.push(p.done));

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(out).toHaveLength(150);
    const at = out.find((f) => f.lat === points[120]![1])!;
    expect(at.hourly.wind_speed_10m![0]).toBeCloseTo(points[120]![1], 1);
    expect(progress.at(-1)).toBe(150);

    await fetchForecasts(request);
    expect(fetchMock).toHaveBeenCalledTimes(2); // all from cache
  });
});
