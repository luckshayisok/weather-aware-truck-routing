import { memo } from "react";
import { formatDayTime } from "../lib/format";
import { levelColor, levelInk } from "../lib/risk";
import type { Checkpoint, Level, RouteOption } from "../lib/types";

export function LevelChip({ level, label }: { level: Level | null; label: string }) {
  return (
    <span className="chip" style={{ background: levelColor(level), color: levelInk(level) }}>
      {label}
    </span>
  );
}

/** Marks the reading that set the checkpoint's level. */
function Reading({ value, driver }: { value: string; driver: boolean }) {
  return driver ? <strong className="driver">{value}</strong> : <>{value}</>;
}

function Row({ cp, onFocus }: { cp: Checkpoint; onFocus: (index: number) => void }) {
  const w = cp.weather;
  return (
    <tr onClick={() => onFocus(cp.index)}>
      <td className="num">
        <button type="button" className="link" onClick={(e) => { e.stopPropagation(); onFocus(cp.index); }}>
          {Math.round(cp.mile)}
        </button>
      </td>
      <td>{formatDayTime(cp.eta)}</td>
      <td>
        <LevelChip level={cp.level} label={cp.level_label} />
      </td>
      {w ? (
        <>
          <td className="num">
            <Reading value={`${Math.round(w.wind_mph)}`} driver={cp.drivers.includes("wind")} />
            <span className="gust"> / {Math.round(w.gust_mph)}</span>
          </td>
          <td className="num">
            <Reading value={w.rain_in_hr.toFixed(2)} driver={cp.drivers.includes("rain")} />
          </td>
          <td className="num">
            <Reading value={w.snow_in_hr.toFixed(2)} driver={cp.drivers.includes("snow")} />
          </td>
        </>
      ) : (
        <td colSpan={3} className="muted">
          Beyond the forecast
        </td>
      )}
    </tr>
  );
}

interface Props {
  route: RouteOption;
  onFocus: (index: number) => void;
}

export const CheckpointTable = memo(function CheckpointTable({ route, onFocus }: Props) {
  return (
    <section className="checkpoints" aria-labelledby="cp-title">
      <h3 id="cp-title">
        Route {route.id} checkpoints <span className="muted">({route.checkpoints.length})</span>
      </h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col" className="num">Mile</th>
              <th scope="col">Arrives</th>
              <th scope="col">Risk</th>
              <th scope="col" className="num" title="Sustained wind / gusts, mph">Wind</th>
              <th scope="col" className="num" title="Inches per hour">Rain</th>
              <th scope="col" className="num" title="Inches per hour">Snow</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((cp) => (
              <Row key={cp.index} cp={cp} onFocus={onFocus} />
            ))}
          </tbody>
        </table>
      </div>
      <p className="results__method">Wind in mph (sustained / gusts), rain and snow in inches per hour. Bold readings set the risk level; gusts are shown for context and not scored.</p>
    </section>
  );
});
