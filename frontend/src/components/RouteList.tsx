import { memo } from "react";
import { formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { LEVELS, LEVEL_LABEL, NO_FORECAST_COLOR, levelColor } from "../lib/risk";
import type { PlanResponse, RouteOption } from "../lib/types";
import { Shield } from "./Shield";

/** Miles at each level as one stacked bar, Low on the left. */
function RiskBar({ route }: { route: RouteOption }) {
  const { miles_by_level, unassessed_miles } = route.summary;
  const total = route.distance_mi || 1;
  const parts = LEVELS.map((lvl) => ({
    key: String(lvl),
    color: levelColor(lvl),
    label: LEVEL_LABEL[lvl],
    miles: miles_by_level[LEVEL_LABEL[lvl]] ?? 0,
  }));
  if (unassessed_miles > 0) {
    parts.push({ key: "none", color: NO_FORECAST_COLOR, label: "No forecast", miles: unassessed_miles });
  }
  const described = parts
    .filter((p) => p.miles > 0)
    .map((p) => `${p.label} ${Math.round(p.miles)} miles`)
    .join(", ");
  return (
    <div className="risk-bar" role="img" aria-label={`Weather along the route: ${described}`}>
      {parts
        .filter((p) => p.miles > 0)
        .map((p) => (
          <span key={p.key} style={{ flexGrow: p.miles / total, background: p.color }} title={`${p.label}: ${Math.round(p.miles)} mi`} />
        ))}
    </div>
  );
}

function RouteRow({ route, selected, onSelect }: { route: RouteOption; selected: boolean; onSelect: (id: string) => void }) {
  const m = route.summary.miles_by_level;
  const noTravel = m["No Travel"] ?? 0;
  return (
    <li>
      <button
        type="button"
        className={`route-row${selected ? " route-row--selected" : ""}`}
        aria-pressed={selected}
        onClick={() => onSelect(route.id)}
      >
        <span className="route-row__head">
          <Shield letter={route.id} muted={!route.recommended} />
          <span className="route-row__time">{formatDuration(route.duration_s)}</span>
          <span className="route-row__dist">{formatMiles(route.distance_mi)}</span>
          {route.recommended && <span className="tag">Recommended</span>}
        </span>
        <RiskBar route={route} />
        <span className="route-row__stats">
          {noTravel > 0 && (
            <span className="stat stat--alarm">
              <b>{Math.round(noTravel)}</b> mi No Travel
            </span>
          )}
          <span className="stat">
            <b>{Math.round(m.Severe ?? 0)}</b> mi Severe
          </span>
          <span className="stat">
            <b>{Math.round(m.High ?? 0)}</b> mi High
          </span>
          <span className="stat">
            Avg risk <b>{route.summary.avg_risk.toFixed(2)}</b>
          </span>
        </span>
        <span className="route-row__arrive">Arrives {formatDayTime(route.arrival)}</span>
      </button>
    </li>
  );
}

interface Props {
  plan: PlanResponse;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export const RouteList = memo(function RouteList({ plan, selectedId, onSelect }: Props) {
  const rec = plan.recommendation;
  const best = plan.routes.find((r) => r.id === rec.route_id);
  const ordered = [...plan.routes].sort((a, b) => a.rank - b.rank);
  return (
    <section className="results" aria-labelledby="results-title">
      <div className="verdict">
        <h2 id="results-title">
          Take Route {rec.route_id}
          {best && <span className="verdict__sub">{formatDuration(best.duration_s)}, arriving {formatDayTime(best.arrival)}</span>}
        </h2>
        {rec.reasons.length > 0 && (
          <ul className="verdict__reasons">
            {rec.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        )}
        {rec.warning && (
          <p className="warning" role="alert">
            {rec.warning}
          </p>
        )}
      </div>

      <ol className="route-list" aria-label="Route options, best first">
        {ordered.map((route) => (
          <RouteRow key={route.id} route={route} selected={route.id === selectedId} onSelect={onSelect} />
        ))}
      </ol>
      <p className="results__method">
        Ranked by fewest Severe miles, then fewest High miles, then lowest average risk (0 Low to 4 No
        Travel), then shortest time. Each checkpoint uses the forecast for the hour the truck reaches it.
      </p>
    </section>
  );
});
