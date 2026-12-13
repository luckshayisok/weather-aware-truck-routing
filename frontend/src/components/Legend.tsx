import { useState } from "react";
import { LEVELS, LEVEL_LABEL, THRESHOLDS, levelColor } from "../lib/risk";

/** Risk colours, with the brief's thresholds one click away. */
export function Legend({ loadLb }: { loadLb: number | null }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="legend">
      <ul className="legend__scale">
        {LEVELS.map((lvl) => (
          <li key={lvl}>
            <i style={{ background: levelColor(lvl) }} />
            {LEVEL_LABEL[lvl]}
          </li>
        ))}
      </ul>
      <button type="button" className="link legend__more" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? "Hide thresholds" : "Thresholds"}
      </button>
      {open && (
        <div className="legend__table">
          <table>
            <thead>
              <tr>
                <th scope="col" />
                {LEVELS.map((lvl) => (
                  <th scope="col" key={lvl}>
                    <i style={{ background: levelColor(lvl) }} title={LEVEL_LABEL[lvl]} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {THRESHOLDS.map((t) => (
                <tr key={t.name}>
                  <th scope="row">
                    {t.name} <span className="muted">{t.unit}</span>
                  </th>
                  {t.bands.map((band) => (
                    <td key={band}>{band}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p>
            Load rules: wind 45–54 mph is No Travel above 30,000 lb; 35–44 mph is Severe above 40,000 lb.
            {loadLb !== null && <> This plan uses {loadLb.toLocaleString("en-US")} lb.</>}
          </p>
        </div>
      )}
    </div>
  );
}
