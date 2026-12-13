import { useMutation } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { CheckpointTable } from "./components/CheckpointTable";
import { Legend } from "./components/Legend";
import { type MapFocus, MapView } from "./components/MapView";
import { RouteList } from "./components/RouteList";
import { Timeline } from "./components/Timeline";
import { TripForm } from "./components/TripForm";
import { ApiError, type PlanProgress, planTrip } from "./lib/api";
import type { HeatmapVariable, PlanInput } from "./lib/types";

const TIMELINE_HEIGHT = 150;
const NO_ERRORS: Record<string, string> = {};

function progressText(p: PlanProgress | null): string {
  switch (p?.stage) {
    case "places":
      return "Looking up the places…";
    case "weather":
      if (p.progress.kind === "waiting") {
        return `The weather service allows a set number of lookups a minute. Continuing in ${p.progress.seconds} s…`;
      }
      return p.progress.total === 0
        ? "Reading the forecast…"
        : `Reading the forecast for ${p.progress.total} points along the routes (${p.progress.done} done)…`;
    case "scoring":
      return "Scoring every checkpoint and ranking the routes…";
    default:
      return "Finding three routes…";
  }
}

export function App() {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [variable, setVariable] = useState<HeatmapVariable>("overall");
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const panelRef = useRef<HTMLElement>(null);

  const [progress, setProgress] = useState<PlanProgress | null>(null);
  const planning = useMutation({
    mutationFn: (input: PlanInput) => planTrip(input, setProgress),
    onSettled: () => setProgress(null),
  });
  const plan = planning.data ?? null;

  // A new plan starts on the recommended route at departure time.
  useEffect(() => {
    if (!plan) return;
    setSelectedId(plan.recommendation.route_id);
    setHour(0);
    setPlaying(false);
    setFocus(null);
    panelRef.current?.querySelector(".results")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [plan]);

  const { mutate } = planning; // stable across renders, so TripForm's memo holds
  const submit = useCallback((input: PlanInput) => mutate(input), [mutate]);
  const focusCheckpoint = useCallback(
    (index: number) => setFocus((f) => ({ routeId: selectedId ?? "", index, nonce: (f?.nonce ?? 0) + 1 })),
    [selectedId],
  );

  const error = planning.error instanceof ApiError ? planning.error : null;
  const selected = plan?.routes.find((r) => r.id === selectedId);

  return (
    <div className="app">
      <aside className="panel" ref={panelRef}>
        <header className="masthead">
          <svg className="masthead__mark" viewBox="0 0 32 32" width="30" height="30" aria-hidden="true">
            <path d="M16 1.5c4.2 2.1 8.4 2.7 12.6 2.1-.2 12.1-3.8 20.8-12.6 27-8.8-6.2-12.4-14.9-12.6-27 4.2.6 8.4 0 12.6-2.1Z" />
            <path className="masthead__lane" d="M9 17h14" />
          </svg>
          <div>
            <h1>Weather-aware truck routing</h1>
            <p>Three routes, checked against the forecast for the hour your truck reaches each stretch.</p>
          </div>
        </header>

        <TripForm busy={planning.isPending} serverErrors={error?.fields ?? NO_ERRORS} onSubmit={submit} />

        {planning.isPending && (
          <div className="status" role="status">
            <span className="spinner" aria-hidden="true" />
            <p>{progressText(progress)}</p>
          </div>
        )}
        {planning.isError && !planning.isPending && (
          <p className="error-banner" role="alert">
            {error?.message ?? "Planning failed. Try again."}
          </p>
        )}

        {plan && !planning.isPending && (
          <>
            <RouteList plan={plan} selectedId={selectedId} onSelect={setSelectedId} />
            {selected && <CheckpointTable route={selected} onFocus={focusCheckpoint} />}
          </>
        )}
      </aside>

      <main className="stage">
        <MapView
          plan={plan}
          selectedId={selectedId}
          onSelect={setSelectedId}
          heatmap={plan?.heatmap}
          variable={variable}
          hour={hour}
          showHeatmap={showHeatmap}
          focus={focus}
          bottomInset={plan ? TIMELINE_HEIGHT : 0}
        />
        <Legend loadLb={plan?.plan.load_lb ?? null} />
        {plan ? (
          <Timeline
            departureAt={plan.plan.departure_at}
            route={selected}
            heatmap={plan.heatmap}
            hour={hour}
            onHour={setHour}
            playing={playing}
            onPlaying={setPlaying}
            variable={variable}
            onVariable={setVariable}
            showHeatmap={showHeatmap}
            onShowHeatmap={setShowHeatmap}
          />
        ) : (
          <p className="stage__hint">Plan a trip to see its routes, checkpoints and a 48-hour weather timeline here.</p>
        )}
      </main>
    </div>
  );
}
