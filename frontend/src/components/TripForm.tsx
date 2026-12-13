import { memo, useEffect, useState } from "react";
import { localZoneName, nextWholeHour, toLocalInputValue } from "../lib/format";
import type { PlanInput, Place } from "../lib/types";
import { PlaceInput, type PlaceValue } from "./PlaceInput";

const MAX_DAYS_AHEAD = 5; // matches the backend's MAX_DEPARTURE_DAYS_AHEAD
const MAX_LOAD_LB = 200_000;
const INTERVALS = [10, 25, 50] as const;

const EXAMPLES: { name: string; origin: Place; destination: Place }[] = [
  {
    name: "Denver to Salt Lake City",
    origin: { label: "Denver, Colorado, United States", lat: 39.7392, lon: -104.9903 },
    destination: { label: "Salt Lake City, Utah, United States", lat: 40.7608, lon: -111.891 },
  },
  {
    name: "Dallas to Kansas City",
    origin: { label: "Dallas, Texas, United States", lat: 32.7767, lon: -96.797 },
    destination: { label: "Kansas City, Missouri, United States", lat: 39.0997, lon: -94.5786 },
  },
  {
    name: "Chicago to Minneapolis",
    origin: { label: "Chicago, Illinois, United States", lat: 41.8781, lon: -87.6298 },
    destination: { label: "Minneapolis, Minnesota, United States", lat: 44.9778, lon: -93.265 },
  },
];

const EMPTY: PlaceValue = { text: "", place: null };

interface Props {
  busy: boolean;
  serverErrors: Record<string, string>;
  onSubmit: (input: PlanInput) => void;
}

type Errors = Partial<Record<"origin" | "destination" | "departure_at" | "load_lb", string>>;

function validate(origin: PlaceValue, destination: PlaceValue, departure: string, load: string): Errors {
  const errors: Errors = {};
  if (origin.text.trim().length < 2) errors.origin = "Enter a starting place.";
  if (destination.text.trim().length < 2) errors.destination = "Enter a destination.";
  const when = new Date(departure);
  if (!departure || Number.isNaN(when.getTime())) {
    errors.departure_at = "Pick a departure date and time.";
  } else if (when.getTime() < Date.now() - 3600_000) {
    errors.departure_at = "Departure is in the past.";
  } else if (when.getTime() > Date.now() + MAX_DAYS_AHEAD * 86400_000) {
    errors.departure_at = `Pick a time within ${MAX_DAYS_AHEAD} days. Forecasts beyond that are not reliable.`;
  }
  const lb = Number(load);
  if (load.trim() === "" || !Number.isFinite(lb) || lb < 0 || lb > MAX_LOAD_LB) {
    errors.load_lb = `Enter a weight from 0 to ${MAX_LOAD_LB.toLocaleString("en-US")} lb.`;
  }
  return errors;
}

export const TripForm = memo(function TripForm({ busy, serverErrors, onSubmit }: Props) {
  const [origin, setOrigin] = useState<PlaceValue>(EMPTY);
  const [destination, setDestination] = useState<PlaceValue>(EMPTY);
  const [departure, setDeparture] = useState(() => toLocalInputValue(nextWholeHour()));
  const [load, setLoad] = useState("42000");
  const [intervalMi, setIntervalMi] = useState<(typeof INTERVALS)[number]>(25);
  const [errors, setErrors] = useState<Errors>({});
  const now = new Date();

  // Field errors from the server join the local ones; editing a field clears its error.
  useEffect(() => setErrors((e) => ({ ...e, ...serverErrors })), [serverErrors]);
  const clear = (key: keyof Errors) => setErrors((e) => (e[key] ? { ...e, [key]: undefined } : e));

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const found = validate(origin, destination, departure, load);
    setErrors(found);
    if (Object.keys(found).length) return;
    onSubmit({
      origin: origin.place ?? origin.text.trim(),
      destination: destination.place ?? destination.text.trim(),
      departure_at: new Date(departure).toISOString(),
      load_lb: Number(load),
      interval_mi: intervalMi,
    });
  }

  function applyExample(example: (typeof EXAMPLES)[number]) {
    setOrigin({ text: example.origin.label, place: example.origin });
    setDestination({ text: example.destination.label, place: example.destination });
    setErrors({});
  }

  function swap() {
    setOrigin(destination);
    setDestination(origin);
    clear("origin");
    clear("destination");
  }

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <div className="trip-form__places">
        <PlaceInput
          label="From"
          placeholder="City or address"
          value={origin}
          onChange={(v) => {
            setOrigin(v);
            clear("origin");
          }}
          error={errors.origin}
        />
        <button type="button" className="swap" onClick={swap} title="Swap start and destination" aria-label="Swap start and destination">
          <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
            <path d="M6 3v12M6 15l-3-3M6 15l3-3M14 17V5M14 5l-3 3M14 5l3 3" />
          </svg>
        </button>
        <PlaceInput
          label="To"
          placeholder="City or address"
          value={destination}
          onChange={(v) => {
            setDestination(v);
            clear("destination");
          }}
          error={errors.destination}
        />
      </div>

      <div className="trip-form__row">
        <div className="field">
          <label htmlFor="departure">Departure</label>
          <input
            id="departure"
            type="datetime-local"
            value={departure}
            min={toLocalInputValue(new Date(now.getTime() - 3600_000))}
            max={toLocalInputValue(new Date(now.getTime() + MAX_DAYS_AHEAD * 86400_000))}
            onChange={(e) => {
              setDeparture(e.target.value);
              clear("departure_at");
            }}
            aria-invalid={Boolean(errors.departure_at)}
            aria-describedby="departure-hint"
          />
          {errors.departure_at ? (
            <p className="field__error" id="departure-hint">{errors.departure_at}</p>
          ) : (
            <p className="field__hint" id="departure-hint">Your local time ({localZoneName()})</p>
          )}
        </div>
        <div className="field">
          <label htmlFor="load">Load weight</label>
          <div className="with-unit">
            <input
              id="load"
              type="number"
              inputMode="numeric"
              min={0}
              max={MAX_LOAD_LB}
              step={500}
              value={load}
              onChange={(e) => {
                setLoad(e.target.value);
                clear("load_lb");
              }}
              aria-invalid={Boolean(errors.load_lb)}
              aria-describedby="load-hint"
            />
            <span>lb</span>
          </div>
          {errors.load_lb ? (
            <p className="field__error" id="load-hint">{errors.load_lb}</p>
          ) : (
            <p className="field__hint" id="load-hint">Wind limits tighten above 30,000 and 40,000 lb</p>
          )}
        </div>
      </div>

      <fieldset className="field segmented">
        <legend>Check the weather every</legend>
        <div className="segmented__options">
          {INTERVALS.map((mi) => (
            <label key={mi}>
              <input
                type="radio"
                name="interval"
                value={mi}
                checked={intervalMi === mi}
                onChange={() => setIntervalMi(mi)}
              />
              <span>{mi} miles</span>
            </label>
          ))}
        </div>
      </fieldset>

      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Planning routes…" : "Plan routes"}
      </button>

      <div className="examples">
        <span>Or try</span>
        {EXAMPLES.map((ex) => (
          <button key={ex.name} type="button" className="link" onClick={() => applyExample(ex)}>
            {ex.name}
          </button>
        ))}
      </div>
    </form>
  );
});
