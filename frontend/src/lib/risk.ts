import type { Level } from "./types";

export const LEVELS: readonly Level[] = [0, 1, 2, 3, 4];

export const LEVEL_LABEL: Record<Level, string> = {
  0: "Low",
  1: "Moderate",
  2: "High",
  3: "Severe",
  4: "No Travel",
};

/** Risk scale: green to plum. Each step darkens as well as shifting hue, so
 * the order still reads in greyscale and for red-green colour blindness. */
export const LEVEL_COLOR: Record<Level, string> = {
  0: "#3a9e6e",
  1: "#e2bd2f",
  2: "#ef8622",
  3: "#cf3127",
  4: "#5a1758",
};

export const NO_FORECAST_COLOR = "#9aa5b1";

export function levelColor(level: Level | null): string {
  return level === null ? NO_FORECAST_COLOR : LEVEL_COLOR[level];
}

export function levelLabel(level: Level | null): string {
  return level === null ? "No forecast" : LEVEL_LABEL[level];
}

/** Text colour that stays readable on top of a level's fill. */
export function levelInk(level: Level | null): string {
  return level === 1 || level === 2 ? "#1c2430" : "#ffffff";
}

/** Thresholds from the brief, shown in the legend. */
export const THRESHOLDS: { name: string; unit: string; bands: string[] }[] = [
  { name: "Wind", unit: "mph", bands: ["< 25", "25–34", "35–44", "45–54", "≥ 55"] },
  { name: "Rain", unit: "in/hr", bands: ["< 0.10", "0.10–0.25", "0.25–0.50", "0.50–1.00", "> 1.00"] },
  { name: "Snow", unit: "in/hr", bands: ["< 0.5", "0.5–1.0", "1.0–2.0", "2.0–3.0", "> 3.0"] },
];
