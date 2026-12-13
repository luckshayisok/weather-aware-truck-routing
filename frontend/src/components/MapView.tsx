import type { ExpressionSpecification } from "@maplibre/maplibre-gl-style-spec";
import type { Feature, FeatureCollection, LineString, Point } from "geojson";
import {
  AttributionControl,
  type GeoJSONSource,
  LngLatBounds,
  Map as MapLibreMap,
  type MapLayerMouseEvent,
  Marker,
  NavigationControl,
  Popup,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
// MapLibre finds its worker next to its own module file, which breaks once a
// bundler moves things around. Let Vite bundle the worker and pass its URL.
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useMemo, useRef, useState } from "react";
import { formatDayTime } from "../lib/format";
import { cellLevel, cellSquares } from "../lib/heatmap";
import { LEVEL_COLOR, NO_FORECAST_COLOR, levelColor, levelInk } from "../lib/risk";
import { truckAt } from "../lib/truck";
import type { Checkpoint, HeatmapResponse, HeatmapVariable, PlanResponse, RouteOption } from "../lib/types";

setWorkerUrl(maplibreWorkerUrl);

// Keyless vector basemap. Light and low-contrast so risk colours stand out.
const STYLE_URL = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";
const US_VIEW = { center: [-97, 38.5] as [number, number], zoom: 3.6 };

export interface MapFocus {
  routeId: string;
  index: number;
  /** Changes on every request so focusing the same checkpoint twice still flies. */
  nonce: number;
}

interface Props {
  plan: PlanResponse | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  heatmap: HeatmapResponse | undefined;
  variable: HeatmapVariable;
  hour: number;
  showHeatmap: boolean;
  focus: MapFocus | null;
  /** Space the timeline covers at the bottom of the map, in px. */
  bottomInset: number;
}

// Colour by level; -1 means no forecast.
const levelMatch = (input: ExpressionSpecification): ExpressionSpecification => [
  "match",
  input,
  0, LEVEL_COLOR[0],
  1, LEVEL_COLOR[1],
  2, LEVEL_COLOR[2],
  3, LEVEL_COLOR[3],
  4, LEVEL_COLOR[4],
  NO_FORECAST_COLOR,
];

const heatLevel: ExpressionSpecification = ["coalesce", ["feature-state", "level"], -1];

function routeFeatures(plan: PlanResponse, selectedId: string | null): FeatureCollection<LineString> {
  return {
    type: "FeatureCollection",
    features: plan.routes.flatMap((route) =>
      route.segments.map(
        (seg): Feature<LineString> => ({
          type: "Feature",
          properties: { route: route.id, level: seg.level ?? -1, selected: route.id === selectedId ? 1 : 0 },
          geometry: { type: "LineString", coordinates: seg.path },
        }),
      ),
    ),
  };
}

function checkpointFeatures(route: RouteOption | undefined): FeatureCollection<Point> {
  return {
    type: "FeatureCollection",
    features: (route?.checkpoints ?? []).map((cp) => ({
      type: "Feature",
      id: cp.index,
      properties: { index: cp.index, level: cp.level ?? -1 },
      geometry: { type: "Point", coordinates: [cp.lon, cp.lat] },
    })),
  };
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

function checkpointHtml(routeId: string, cp: Checkpoint): string {
  const w = cp.weather;
  const chip = `<span class="chip" style="background:${levelColor(cp.level)};color:${levelInk(cp.level)}">${escapeHtml(cp.level_label)}</span>`;
  const mark = (name: string, value: string) =>
    cp.drivers.includes(name as "wind") ? `<strong class="driver">${value}</strong>` : value;
  const rows = w
    ? `<dl>
        <dt>Wind</dt><dd>${mark("wind", `${Math.round(w.wind_mph)} mph`)} <span class="gust">gusts ${Math.round(w.gust_mph)}</span></dd>
        <dt>Rain</dt><dd>${mark("rain", `${w.rain_in_hr.toFixed(2)} in/h`)}</dd>
        <dt>Snow</dt><dd>${mark("snow", `${w.snow_in_hr.toFixed(2)} in/h`)}</dd>
      </dl>`
    : `<p class="muted">No forecast this far ahead.</p>`;
  return `<div class="cp-popup">
    <p class="cp-popup__title">Route ${escapeHtml(routeId)}, mile ${Math.round(cp.mile)} ${chip}</p>
    <p class="cp-popup__eta">Truck arrives ${escapeHtml(formatDayTime(cp.eta))}</p>
    ${rows}
  </div>`;
}

function pinElement(kind: "origin" | "destination", label: string): HTMLElement {
  const el = document.createElement("div");
  el.className = `pin pin--${kind}`;
  el.title = label;
  const name = document.createElement("span");
  name.textContent = label.split(",")[0] ?? label;
  el.append(name);
  return el;
}

function shieldElement(id: string, onClick: () => void): HTMLElement {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "map-shield";
  el.setAttribute("aria-label", `Select route ${id}`);
  el.innerHTML = `<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M16 1.5c4.2 2.1 8.4 2.7 12.6 2.1-.2 12.1-3.8 20.8-12.6 27-8.8-6.2-12.4-14.9-12.6-27 4.2.6 8.4 0 12.6-2.1Z"/><text x="16" y="21" text-anchor="middle">${escapeHtml(id)}</text></svg>`;
  el.addEventListener("click", (e) => {
    e.stopPropagation();
    onClick();
  });
  return el;
}

function truckElement(): HTMLElement {
  const el = document.createElement("div");
  el.className = "truck";
  el.innerHTML = `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M2 6.5h11v9H2zM13 9.5h4.2l2.8 3.2v2.8H13z"/><circle cx="6" cy="17" r="2"/><circle cx="16.5" cy="17" r="2"/></svg>`;
  return el;
}

/** Spread the route shields along their routes so they don't stack where routes share road. */
const SHIELD_POSITION: Record<string, number> = { A: 0.5, B: 0.38, C: 0.62 };

export function MapView({ plan, selectedId, onSelect, heatmap, variable, hour, showHeatmap, focus, bottomInset }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false);
  const popupRef = useRef<Popup | null>(null);
  const pinnedRef = useRef(false);
  const truckRef = useRef<Marker | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  /** A pinned popup (from a click) stays until closed; a hover one follows the pointer. */
  function openPopup(map: MapLibreMap, routeId: string, cp: Checkpoint, pinned: boolean): Popup {
    const popup = new Popup({ closeButton: pinned, closeOnClick: pinned, offset: 10, maxWidth: "260px" })
      .setLngLat([cp.lon, cp.lat])
      .setHTML(checkpointHtml(routeId, cp))
      .addTo(map);
    if (pinned) popup.on("close", () => (pinnedRef.current = false));
    return popup;
  }

  const selected = useMemo(() => plan?.routes.find((r) => r.id === selectedId), [plan, selectedId]);
  const selectedRef = useRef(selected);
  selectedRef.current = selected;

  // Create the map once.
  useEffect(() => {
    const map = new MapLibreMap({
      container: containerRef.current!,
      style: STYLE_URL,
      ...US_VIEW,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    mapRef.current = map;
    map.touchZoomRotate.disableRotation();
    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new ScaleControl({ unit: "imperial" }), "bottom-left");
    map.addControl(new AttributionControl({ compact: true }), "bottom-right");

    map.on("load", () => {
      // Draw our layers under the basemap's labels so place names stay readable.
      const firstLabel = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
      const empty: FeatureCollection = { type: "FeatureCollection", features: [] };

      map.addSource("heat", { type: "geojson", data: empty });
      map.addLayer(
        {
          id: "heat-fill",
          type: "fill",
          source: "heat",
          paint: {
            "fill-color": levelMatch(heatLevel),
            "fill-opacity": ["match", heatLevel, -1, 0.1, 0, 0.2, 1, 0.42, 0.55],
            "fill-antialias": false,
          },
        },
        firstLabel,
      );

      map.addSource("routes", { type: "geojson", data: empty });
      map.addLayer(
        {
          id: "routes-casing",
          type: "line",
          source: "routes",
          layout: { "line-join": "round", "line-cap": "round", "line-sort-key": ["get", "selected"] },
          paint: {
            "line-color": ["case", ["==", ["get", "selected"], 1], "#1c2430", "#ffffff"],
            "line-width": ["interpolate", ["linear"], ["zoom"], 4, ["case", ["==", ["get", "selected"], 1], 7, 4.5], 10, ["case", ["==", ["get", "selected"], 1], 12, 8]],
            "line-opacity": ["case", ["==", ["get", "selected"], 1], 0.9, 0.85],
          },
        },
        firstLabel,
      );
      map.addLayer(
        {
          id: "routes-line",
          type: "line",
          source: "routes",
          layout: { "line-join": "round", "line-cap": "round", "line-sort-key": ["get", "selected"] },
          paint: {
            "line-color": levelMatch(["get", "level"]),
            "line-width": ["interpolate", ["linear"], ["zoom"], 4, ["case", ["==", ["get", "selected"], 1], 4.5, 2.5], 10, ["case", ["==", ["get", "selected"], 1], 8, 5]],
            "line-opacity": ["case", ["==", ["get", "selected"], 1], 1, 0.55],
          },
        },
        firstLabel,
      );

      map.addSource("checkpoints", { type: "geojson", data: empty });
      map.addLayer({
        id: "checkpoints",
        type: "circle",
        source: "checkpoints",
        paint: {
          "circle-color": levelMatch(["get", "level"]),
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ["case", ["boolean", ["feature-state", "hover"], false], 6, 3.5], 10, ["case", ["boolean", ["feature-state", "hover"], false], 9, 6]],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 1.5,
        },
      });

      // Clicking a route line selects it.
      map.on("click", "routes-line", (e: MapLayerMouseEvent) => {
        const id = e.features?.[0]?.properties?.route;
        if (typeof id === "string") onSelectRef.current(id);
      });
      map.on("mouseenter", "routes-line", () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", "routes-line", () => (map.getCanvas().style.cursor = ""));

      // Checkpoint details on hover (desktop) or tap (touch).
      let hovered: number | null = null;
      const setHover = (index: number | null) => {
        if (hovered !== null) map.setFeatureState({ source: "checkpoints", id: hovered }, { hover: false });
        hovered = index;
        if (index !== null) map.setFeatureState({ source: "checkpoints", id: index }, { hover: true });
      };
      const show = (e: MapLayerMouseEvent, pin: boolean) => {
        const index = e.features?.[0]?.properties?.index;
        const route = selectedRef.current;
        const cp = typeof index === "number" ? route?.checkpoints[index] : undefined;
        if (!route || !cp) return;
        setHover(cp.index);
        pinnedRef.current = pin;
        popupRef.current?.remove();
        popupRef.current = openPopup(map, route.id, cp, pin);
      };
      map.on("mousemove", "checkpoints", (e) => {
        map.getCanvas().style.cursor = "pointer";
        if (!pinnedRef.current) show(e, false);
      });
      map.on("mouseleave", "checkpoints", () => {
        map.getCanvas().style.cursor = "";
        if (!pinnedRef.current) {
          popupRef.current?.remove();
          setHover(null);
        }
      });
      map.on("click", "checkpoints", (e) => show(e, true));

      setReady(true);
    });

    return () => {
      map.remove(); // also removes its markers and popups
      mapRef.current = null;
      truckRef.current = null;
      popupRef.current = null;
      setReady(false);
    };
  }, []);

  // Routes, pins and shields for a new plan; fit the view to them.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    popupRef.current?.remove();
    pinnedRef.current = false;
    if (!plan) {
      (map.getSource("routes") as GeoJSONSource).setData({ type: "FeatureCollection", features: [] });
      return;
    }
    const bounds = new LngLatBounds();
    for (const route of plan.routes) for (const [lon, lat] of route.path) bounds.extend([lon, lat]);
    // On small screens the timeline sits below the map (see styles.css), not over it.
    const overlaid = !window.matchMedia("(max-width: 900px)").matches;
    map.fitBounds(bounds, {
      padding: { top: 56, right: 48, bottom: (overlaid ? bottomInset : 0) + 40, left: 48 },
      duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 900,
    });

    const markers: Marker[] = [
      new Marker({ element: pinElement("origin", plan.plan.origin.label) }).setLngLat([plan.plan.origin.lon, plan.plan.origin.lat]),
      new Marker({ element: pinElement("destination", plan.plan.destination.label) }).setLngLat([plan.plan.destination.lon, plan.plan.destination.lat]),
      ...plan.routes.map((route) => {
        const last = route.path[route.path.length - 1];
        const target = (last?.[2] ?? 0) * (SHIELD_POSITION[route.id] ?? 0.5);
        const point = route.path.find((p) => p[2] >= target) ?? last!;
        return new Marker({ element: shieldElement(route.id, () => onSelectRef.current(route.id)) }).setLngLat([point[0], point[1]]);
      }),
    ];
    markers.forEach((m) => m.addTo(map));
    return () => markers.forEach((m) => m.remove());
    // bottomInset only matters at fit time; re-fitting when it changes would fight the user.
  }, [plan, ready]);

  // Recolour routes and swap checkpoints when the selection changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !plan) return;
    (map.getSource("routes") as GeoJSONSource).setData(routeFeatures(plan, selectedId));
    (map.getSource("checkpoints") as GeoJSONSource).setData(checkpointFeatures(selected));
    containerRef.current?.querySelectorAll<HTMLElement>(".map-shield").forEach((el) => {
      el.classList.toggle("map-shield--selected", el.textContent === selectedId);
    });
    if (!pinnedRef.current) popupRef.current?.remove();
  }, [plan, selected, selectedId, ready]);

  // Heatmap geometry, once per corridor.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const source = map.getSource("heat") as GeoJSONSource;
    source.setData(heatmap ? cellSquares(heatmap) : { type: "FeatureCollection", features: [] });
  }, [heatmap, ready]);

  // Heatmap colours for the current hour: only feature-state changes, so
  // scrubbing never re-uploads geometry.
  const wholeHour = Math.min(Math.floor(hour), (heatmap?.hours.length ?? 1) - 1);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !heatmap) return;
    for (let i = 0; i < heatmap.cells.length; i++) {
      map.setFeatureState({ source: "heat", id: i }, { level: cellLevel(heatmap, variable, wholeHour, i) ?? -1 });
    }
  }, [heatmap, variable, wholeHour, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setLayoutProperty("heat-fill", "visibility", showHeatmap ? "visible" : "none");
  }, [showHeatmap, ready]);

  // The truck: where the selected route's truck is at the slider time.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !selected) {
      truckRef.current?.remove();
      truckRef.current = null;
      return;
    }
    const pos = truckAt(selected.path, hour * 3600);
    if (!pos) return;
    if (!truckRef.current) truckRef.current = new Marker({ element: truckElement() }).setLngLat([pos.lon, pos.lat]).addTo(map);
    truckRef.current.setLngLat([pos.lon, pos.lat]);
    truckRef.current.getElement().classList.toggle("truck--arrived", pos.arrived);
  }, [selected, hour, ready]);

  useEffect(() => () => void truckRef.current?.remove(), []);

  // Fly to a checkpoint picked in the table and pin its details.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !focus || !plan) return;
    const route = plan.routes.find((r) => r.id === focus.routeId);
    const cp = route?.checkpoints[focus.index];
    if (!route || !cp) return;
    map.flyTo({ center: [cp.lon, cp.lat], zoom: Math.max(map.getZoom(), 7.5), duration: 800 });
    popupRef.current?.remove();
    pinnedRef.current = true;
    popupRef.current = openPopup(map, route.id, cp, true);
  }, [focus, plan, ready]);

  return <div ref={containerRef} className="map" role="region" aria-label="Map of route options and weather risk" />;
}
