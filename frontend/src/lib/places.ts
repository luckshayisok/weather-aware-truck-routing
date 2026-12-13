import type { Place } from "./types";

// Place search runs in the browser against Photon (OpenStreetMap data). Many
// cloud hosts' shared IPs are blocked or throttled by it, but a visitor's own
// connection is not.
const PHOTON_URL = "https://photon.komoot.io/api/";

interface PhotonFeature {
  geometry: { coordinates: [number, number] };
  properties: Record<string, string | undefined>;
}

/** "Name, City, State, Country" without repeats (same as the backend). */
export function placeLabel(props: Record<string, string | undefined>): string {
  const parts: string[] = [];
  for (const key of ["name", "city", "state", "country"]) {
    const value = props[key];
    if (value && !parts.includes(value)) parts.push(value);
  }
  return parts.join(", ");
}

export function toPlaces(features: PhotonFeature[]): Place[] {
  const seen = new Set<string>();
  const places: Place[] = [];
  for (const f of features) {
    const label = placeLabel(f.properties ?? {});
    if (!label || seen.has(label)) continue;
    seen.add(label);
    const [lon, lat] = f.geometry.coordinates;
    places.push({ label, lon, lat });
  }
  return places;
}

export class PlaceSearchError extends Error {}

export async function searchPlaces(query: string, signal?: AbortSignal, limit = 6): Promise<Place[]> {
  const url = `${PHOTON_URL}?${new URLSearchParams({ q: query, limit: String(limit), lang: "en" })}`;
  let res: Response;
  try {
    res = await fetch(url, { signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new PlaceSearchError("Place search is unreachable. Check your connection, or pick an example trip.");
  }
  if (!res.ok) throw new PlaceSearchError(`Place search failed (${res.status}). Try again in a moment.`);
  const data = (await res.json()) as { features?: PhotonFeature[] };
  return toPlaces(data.features ?? []);
}

/** Best match for typed text that was not picked from the suggestions. */
export async function findPlace(query: string): Promise<Place> {
  const [first] = await searchPlaces(query, undefined, 1);
  if (!first) throw new PlaceSearchError(`Couldn't find "${query}". Check the spelling or pick a suggestion.`);
  return first;
}
