import type { FeatureCollection, Polygon } from "geojson";
import type { HeatmapResponse, HeatmapVariable, Level } from "./types";

export const HEATMAP_HOURS = 48;

/** One square per grid point, built once per plan. Feature ids are the cell
 * index, so the slider can recolour cells with feature-state instead of
 * re-uploading geometry. */
export function cellSquares(heatmap: HeatmapResponse): FeatureCollection<Polygon> {
  const half = heatmap.step_deg / 2;
  return {
    type: "FeatureCollection",
    features: heatmap.cells.map(([lon, lat], i) => ({
      type: "Feature",
      id: i,
      properties: {},
      geometry: {
        type: "Polygon",
        coordinates: [
          [
            [lon - half, lat - half],
            [lon + half, lat - half],
            [lon + half, lat + half],
            [lon - half, lat + half],
            [lon - half, lat - half],
          ],
        ],
      },
    })),
  };
}

/** Level of cell `index` at whole hour `hour`, or null when there is no forecast. */
export function cellLevel(
  heatmap: HeatmapResponse,
  variable: HeatmapVariable,
  hour: number,
  index: number,
): Level | null {
  const ch = heatmap.levels[variable].charCodeAt(hour * heatmap.cells.length + index);
  const value = ch - 48; // '0'
  return value >= 0 && value <= 4 ? (value as Level) : null;
}

/** Count of cells per level at one hour, for the timeline readout. */
export function levelCounts(
  heatmap: HeatmapResponse,
  variable: HeatmapVariable,
  hour: number,
): number[] {
  const counts = [0, 0, 0, 0, 0];
  for (let i = 0; i < heatmap.cells.length; i++) {
    const level = cellLevel(heatmap, variable, hour, i);
    if (level !== null) counts[level]! += 1;
  }
  return counts;
}

/** Highest level anywhere in the corridor for each hour: the timeline's
 * "storm strip", so a user can see where bad hours are before scrubbing. */
export function worstByHour(heatmap: HeatmapResponse, variable: HeatmapVariable): (Level | null)[] {
  const n = heatmap.cells.length;
  const out: (Level | null)[] = [];
  for (let h = 0; h < heatmap.hours.length; h++) {
    let worst: Level | null = null;
    for (let i = 0; i < n; i++) {
      const level = cellLevel(heatmap, variable, h, i);
      if (level !== null && (worst === null || level > worst)) worst = level;
    }
    out.push(worst);
  }
  return out;
}
