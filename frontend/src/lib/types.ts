// Shapes of the Django API responses (see backend/planner/services.py).

/** 0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel. null = no forecast. */
export type Level = 0 | 1 | 2 | 3 | 4;

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface Weather {
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
}

export interface Checkpoint {
  index: number;
  mile: number;
  lon: number;
  lat: number;
  eta: string;
  elapsed_s: number;
  covers_mi: number;
  weather: Weather | null;
  levels: { wind: Level; rain: Level; snow: Level } | null;
  drivers: ("wind" | "rain" | "snow")[];
  level: Level | null;
  level_label: string;
}

export interface RouteSummary {
  /** Miles at each level, keyed by label ("Low", "Moderate", ...). */
  miles_by_level: Record<string, number>;
  unassessed_miles: number;
  avg_risk: number;
  max_level: Level | null;
  max_level_label: string;
}

export interface RiskSegment {
  level: Level | null;
  from_mi: number;
  to_mi: number;
  path: [number, number][];
}

/** [lon, lat, mile, elapsed seconds since departure] */
export type PathPoint = [number, number, number, number];

export interface RouteOption {
  id: string;
  distance_mi: number;
  duration_s: number;
  arrival: string;
  summary: RouteSummary;
  checkpoints: Checkpoint[];
  segments: RiskSegment[];
  path: PathPoint[];
  rank: number;
  recommended: boolean;
}

export interface PlanResponse {
  plan: {
    origin: Place;
    destination: Place;
    departure_at: string;
    load_lb: number;
    interval_mi: number;
  };
  routes: RouteOption[];
  recommendation: {
    route_id: string;
    ranking: string[];
    reasons: string[];
    warning: string | null;
  };
  corridor: { id: string; cells: number; step_deg: number };
  heatmap: HeatmapResponse;
}

export type HeatmapVariable = "overall" | "wind" | "rain" | "snow";

export interface HeatmapResponse {
  corridor_id: string;
  step_deg: number;
  departure_at: string;
  hours: string[];
  /** Grid points [lon, lat]; each is the centre of a step_deg square. */
  cells: [number, number][];
  /** One char per cell per hour, hour-major: '0'-'4', or '-' for no forecast. */
  levels: Record<HeatmapVariable, string>;
}

export interface PlanInput {
  origin: Place | string;
  destination: Place | string;
  departure_at: string;
  load_lb: number;
  interval_mi: 10 | 25 | 50;
}
