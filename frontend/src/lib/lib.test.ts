import { describe, expect, it } from "vitest";
import { cellLevel, cellSquares, levelCounts, worstByHour } from "./heatmap";
import { checkpointAtMile, checkpointStretches, elapsedAtMile, riskRibbon, truckAt } from "./truck";
import { formatDuration, nextWholeHour, toLocalInputValue } from "./format";
import type { Checkpoint, HeatmapResponse, Level, PathPoint } from "./types";

// A straight 100-mile road driven in 2 hours at constant speed.
const path: PathPoint[] = [
  [-100, 35, 0, 0],
  [-99.5, 35, 50, 3600],
  [-99, 35, 100, 7200],
];

function cp(index: number, mile: number, level: Level | null): Checkpoint {
  return {
    index,
    mile,
    lon: 0,
    lat: 0,
    eta: "",
    elapsed_s: mile * 72,
    covers_mi: 0,
    weather: null,
    levels: null,
    drivers: [],
    level,
    level_label: "",
  };
}

describe("truckAt", () => {
  it("interpolates position and mile by elapsed time", () => {
    const pos = truckAt(path, 1800)!;
    expect(pos.mile).toBeCloseTo(25);
    expect(pos.lon).toBeCloseTo(-99.75);
    expect(pos.arrived).toBe(false);
  });

  it("clamps to the ends and flags arrival", () => {
    expect(truckAt(path, -5)!.mile).toBe(0);
    const end = truckAt(path, 99999)!;
    expect(end.mile).toBe(100);
    expect(end.arrived).toBe(true);
  });

  it("returns null for an empty path", () => {
    expect(truckAt([], 10)).toBeNull();
  });

  it("elapsedAtMile is the inverse by distance", () => {
    expect(elapsedAtMile(path, 75)).toBeCloseTo(5400);
  });
});

describe("checkpoint stretches", () => {
  const cps = [cp(0, 0, 0), cp(1, 25, 2), cp(2, 50, 2), cp(3, 75, 3), cp(4, 100, 0)];

  it("splits the road at midpoints between checkpoints", () => {
    expect(checkpointStretches(cps)).toEqual([
      [0, 12.5],
      [12.5, 37.5],
      [37.5, 62.5],
      [62.5, 87.5],
      [87.5, 100],
    ]);
  });

  it("finds the checkpoint covering a mile", () => {
    expect(checkpointAtMile(cps, 5)!.index).toBe(0);
    expect(checkpointAtMile(cps, 12.5)!.index).toBe(1);
    expect(checkpointAtMile(cps, 70)!.index).toBe(3);
    expect(checkpointAtMile(cps, 100)!.index).toBe(4);
  });

  it("lays the risk out on a time axis and merges equal neighbours", () => {
    const ribbon = riskRibbon(cps, path, 4); // 2 h trip on a 4 h axis
    expect(ribbon.map((s) => s.level)).toEqual([0, 2, 3, 0]);
    expect(ribbon[0]!.start).toBe(0);
    expect(ribbon[1]!.start).toBeCloseTo(12.5 / 100 / 2);
    expect(ribbon[1]!.end).toBeCloseTo(62.5 / 100 / 2);
    expect(ribbon[3]!.end).toBeCloseTo(0.5);
  });
});

describe("heatmap", () => {
  // 2 cells x 3 hours, hour-major.
  const heatmap: HeatmapResponse = {
    corridor_id: "x",
    step_deg: 0.2,
    departure_at: "",
    hours: ["h0", "h1", "h2"],
    cells: [
      [-100, 35],
      [-99.8, 35],
    ],
    levels: { overall: "01" + "3-" + "24", wind: "", rain: "", snow: "" },
  };

  it("reads a cell's level for an hour", () => {
    expect(cellLevel(heatmap, "overall", 0, 1)).toBe(1);
    expect(cellLevel(heatmap, "overall", 1, 0)).toBe(3);
    expect(cellLevel(heatmap, "overall", 1, 1)).toBeNull();
    expect(cellLevel(heatmap, "overall", 2, 1)).toBe(4);
  });

  it("builds squares centred on each grid point", () => {
    const fc = cellSquares(heatmap);
    expect(fc.features).toHaveLength(2);
    expect(fc.features[1]!.id).toBe(1);
    expect(fc.features[0]!.geometry.coordinates[0]![0]).toEqual([-100.1, 34.9]);
  });

  it("summarises an hour and the worst level per hour", () => {
    expect(levelCounts(heatmap, "overall", 2)).toEqual([0, 0, 1, 0, 1]);
    expect(worstByHour(heatmap, "overall")).toEqual([1, 3, 4]);
  });
});

describe("format", () => {
  it("formats durations", () => {
    expect(formatDuration(45 * 60)).toBe("45 min");
    expect(formatDuration(15 * 3600 + 5 * 60)).toBe("15 h 05 min");
  });

  it("rounds the default departure up to the next hour", () => {
    const d = nextWholeHour(new Date(2026, 11, 14, 8, 20));
    expect(toLocalInputValue(d)).toBe("2026-12-14T09:00");
  });
});
