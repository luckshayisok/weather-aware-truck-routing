import { memo, useEffect, useMemo, useRef } from "react";
import { formatDayTime, formatHourOffset } from "../lib/format";
import { HEATMAP_HOURS, worstByHour } from "../lib/heatmap";
import { levelColor, levelLabel } from "../lib/risk";
import { checkpointAtMile, riskRibbon, truckAt } from "../lib/truck";
import type { HeatmapResponse, HeatmapVariable, RouteOption } from "../lib/types";

const VARIABLES: { id: HeatmapVariable; label: string }[] = [
  { id: "overall", label: "All weather" },
  { id: "wind", label: "Wind" },
  { id: "rain", label: "Rain" },
  { id: "snow", label: "Snow" },
];

/** Forecast hours per second of playback. */
const PLAY_SPEED = 3;

interface Props {
  departureAt: string;
  route: RouteOption | undefined;
  heatmap: HeatmapResponse | undefined;
  heatmapStatus: "pending" | "error" | "success";
  heatmapError: string | null;
  onRetryHeatmap: () => void;
  hour: number;
  onHour: (hour: number) => void;
  playing: boolean;
  onPlaying: (playing: boolean) => void;
  variable: HeatmapVariable;
  onVariable: (v: HeatmapVariable) => void;
  showHeatmap: boolean;
  onShowHeatmap: (show: boolean) => void;
}

/** Plays the slider forward with requestAnimationFrame, so the truck glides
 * instead of jumping hour to hour. */
function usePlayback(playing: boolean, hour: number, onHour: (h: number) => void, onPlaying: (p: boolean) => void) {
  const hourRef = useRef(hour);
  hourRef.current = hour;
  useEffect(() => {
    if (!playing) return;
    if (hourRef.current >= HEATMAP_HOURS) {
      hourRef.current = 0; // replay from the start
      onHour(0);
    }
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const next = Math.min(HEATMAP_HOURS, hourRef.current + ((now - last) / 1000) * PLAY_SPEED);
      last = now;
      onHour(next);
      if (next >= HEATMAP_HOURS) onPlaying(false);
      else frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, onHour, onPlaying]);
}

export const Timeline = memo(function Timeline(props: Props) {
  const { departureAt, route, heatmap, heatmapStatus, hour, onHour, playing, onPlaying, variable } = props;
  usePlayback(playing, hour, onHour, onPlaying);

  const departure = new Date(departureAt).getTime();
  const now = departure + hour * 3600_000;
  const ribbon = useMemo(() => (route ? riskRibbon(route.checkpoints, route.path, HEATMAP_HOURS) : []), [route]);
  const worst = useMemo(() => (heatmap ? worstByHour(heatmap, variable) : null), [heatmap, variable]);
  const arrivalFrac = route ? Math.min(1, route.duration_s / 3600 / HEATMAP_HOURS) : null;

  const pos = route ? truckAt(route.path, hour * 3600) : null;
  const here = route && pos ? checkpointAtMile(route.checkpoints, pos.mile) : null;
  const ticks = Array.from({ length: HEATMAP_HOURS / 6 + 1 }, (_, i) => i * 6);

  return (
    <section className="timeline" aria-label="Forecast timeline">
      <div className="timeline__bar">
        <button
          type="button"
          className="play"
          onClick={() => onPlaying(!playing)}
          aria-label={playing ? "Pause" : "Play the next 48 hours"}
          title={playing ? "Pause" : "Play the next 48 hours"}
        >
          {playing ? (
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 3h3v10H4zM9 3h3v10H9z" /></svg>
          ) : (
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 2.5v11l9-5.5z" /></svg>
          )}
        </button>
        <div className="timeline__now" aria-live="polite">
          <strong>{formatDayTime(now)}</strong>
          <span>{formatHourOffset(hour)}</span>
        </div>
        {route && pos && (
          <p className="timeline__truck">
            {pos.arrived ? (
              <>Route {route.id} truck has arrived</>
            ) : (
              <>
                Route {route.id} truck at mile {Math.round(pos.mile)},{" "}
                <span className="dot" style={{ background: levelColor(here?.level ?? null) }} />
                {levelLabel(here?.level ?? null)}
                {here && here.drivers.length > 0 && <> ({here.drivers.join(", ")})</>}
              </>
            )}
          </p>
        )}
        <div className="timeline__controls">
          <div className="segmented segmented--small" role="radiogroup" aria-label="Heatmap shows">
            {VARIABLES.map((v) => (
              <label key={v.id}>
                <input
                  type="radio"
                  name="variable"
                  checked={variable === v.id}
                  onChange={() => props.onVariable(v.id)}
                  disabled={!props.showHeatmap}
                />
                <span>{v.label}</span>
              </label>
            ))}
          </div>
          <label className="toggle">
            <input type="checkbox" checked={props.showHeatmap} onChange={(e) => props.onShowHeatmap(e.target.checked)} />
            <span>Heatmap</span>
          </label>
        </div>
      </div>

      <div className="track">
        {/* Worst level anywhere in the corridor, hour by hour. */}
        <div className="track__strip track__strip--corridor" aria-hidden="true">
          {worst
            ? worst.slice(0, HEATMAP_HOURS).map((level, h) => <span key={h} style={{ background: levelColor(level) }} />)
            : null}
        </div>
        {/* What the selected truck drives through, laid out by time. */}
        <div className="track__strip track__strip--route" aria-hidden="true">
          {ribbon.map((stop, i) => (
            <span
              key={i}
              style={{ left: `${stop.start * 100}%`, width: `${(stop.end - stop.start) * 100}%`, background: levelColor(stop.level) }}
            />
          ))}
          {arrivalFrac !== null && arrivalFrac < 1 && (
            <i className="track__arrival" style={{ left: `${arrivalFrac * 100}%` }} title="Arrival" />
          )}
        </div>
        <input
          type="range"
          className="track__range"
          min={0}
          max={HEATMAP_HOURS}
          step={0.25}
          value={hour}
          onChange={(e) => {
            onPlaying(false);
            onHour(Number(e.target.value));
          }}
          aria-label="Hours after departure"
          aria-valuetext={`${formatHourOffset(hour)}, ${formatDayTime(now)}`}
        />
        <div className="track__ticks" aria-hidden="true">
          {ticks.map((h) => (
            <span key={h} className={h % 12 === 0 ? "major" : "minor"} style={{ left: `${(h / HEATMAP_HOURS) * 100}%` }}>
              {h % 12 === 0 ? (h === 0 ? "Depart" : formatDayTime(departure + h * 3600_000)) : null}
            </span>
          ))}
        </div>
      </div>

      <div className="timeline__legend">
        <span>
          <i className="swatch swatch--corridor" /> Worst weather in the corridor each hour
        </span>
        <span>
          <i className="swatch swatch--route" /> Route {route?.id} by when the truck gets there
        </span>
        {heatmapStatus === "pending" && <span className="loading">Loading 48-hour corridor forecast…</span>}
        {heatmapStatus === "error" && (
          <span className="error">
            {props.heatmapError ?? "The corridor forecast didn't load."}{" "}
            <button type="button" className="link" onClick={props.onRetryHeatmap}>
              Try again
            </button>
          </span>
        )}
      </div>
    </section>
  );
});
