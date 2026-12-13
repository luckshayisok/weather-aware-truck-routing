import type { Checkpoint, Level, PathPoint } from "./types";

export interface TruckPosition {
  lon: number;
  lat: number;
  mile: number;
  /** True once the elapsed time is past the arrival time. */
  arrived: boolean;
}

/** Where the truck is `elapsedS` seconds after departure.
 *
 * The path carries elapsed time per point, so this is a binary search plus a
 * linear interpolation: cheap enough to run every animation frame. */
export function truckAt(path: readonly PathPoint[], elapsedS: number): TruckPosition | null {
  const first = path[0];
  const last = path[path.length - 1];
  if (!first || !last) return null;
  if (elapsedS <= first[3]) return { lon: first[0], lat: first[1], mile: first[2], arrived: false };
  if (elapsedS >= last[3]) return { lon: last[0], lat: last[1], mile: last[2], arrived: true };

  let lo = 0;
  let hi = path.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (path[mid]![3] <= elapsedS) lo = mid;
    else hi = mid;
  }
  const a = path[lo]!;
  const b = path[hi]!;
  const span = b[3] - a[3];
  const t = span > 0 ? (elapsedS - a[3]) / span : 0;
  return {
    lon: a[0] + (b[0] - a[0]) * t,
    lat: a[1] + (b[1] - a[1]) * t,
    mile: a[2] + (b[2] - a[2]) * t,
    arrived: false,
  };
}

/** Each checkpoint stands for the road from the midpoint with the previous
 * checkpoint to the midpoint with the next one (as the backend scores it).
 * Returns [fromMile, toMile] for each checkpoint. */
export function checkpointStretches(checkpoints: readonly Checkpoint[]): [number, number][] {
  return checkpoints.map((cp, i) => {
    const prev = checkpoints[i - 1];
    const next = checkpoints[i + 1];
    const from = prev ? (prev.mile + cp.mile) / 2 : cp.mile;
    const to = next ? (cp.mile + next.mile) / 2 : cp.mile;
    return [from, to];
  });
}

/** The checkpoint whose stretch of road contains `mile`: its level is the
 * risk the truck is driving through at that moment. */
export function checkpointAtMile(checkpoints: readonly Checkpoint[], mile: number): Checkpoint | null {
  let found: Checkpoint | null = null;
  const stretches = checkpointStretches(checkpoints);
  for (let i = 0; i < checkpoints.length; i++) {
    if (i === 0 || mile >= stretches[i]![0]) found = checkpoints[i]!;
    else break;
  }
  return found;
}

export interface RibbonStop {
  /** Fraction of the timeline (0..1) where this stretch starts and ends. */
  start: number;
  end: number;
  level: Level | null;
}

/** The route's risk laid out against time, for the timeline ribbon.
 *
 * Each checkpoint covers a stretch of road; the truck drives that stretch
 * during a window of time, which we place on a `totalHours` axis. Equal
 * neighbouring levels merge into one stop. */
export function riskRibbon(
  checkpoints: readonly Checkpoint[],
  path: readonly PathPoint[],
  totalHours: number,
): RibbonStop[] {
  const totalS = totalHours * 3600;
  const stops: RibbonStop[] = [];
  checkpointStretches(checkpoints).forEach(([fromMi, toMi], i) => {
    const level = checkpoints[i]!.level;
    const s = Math.min(1, elapsedAtMile(path, fromMi) / totalS);
    const e = Math.min(1, elapsedAtMile(path, toMi) / totalS);
    if (e <= s) return;
    const prev = stops[stops.length - 1];
    if (prev && prev.level === level) prev.end = e;
    else stops.push({ start: s, end: e, level });
  });
  return stops;
}

/** Inverse of truckAt by distance: seconds after departure at `mile`. */
export function elapsedAtMile(path: readonly PathPoint[], mile: number): number {
  const first = path[0];
  const last = path[path.length - 1];
  if (!first || !last) return 0;
  if (mile <= first[2]) return first[3];
  if (mile >= last[2]) return last[3];
  let lo = 0;
  let hi = path.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (path[mid]![2] <= mile) lo = mid;
    else hi = mid;
  }
  const a = path[lo]!;
  const b = path[hi]!;
  const span = b[2] - a[2];
  const t = span > 0 ? (mile - a[2]) / span : 0;
  return a[3] + (b[3] - a[3]) * t;
}
