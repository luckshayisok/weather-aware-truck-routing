import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { searchPlaces } from "../lib/places";
import type { Place } from "../lib/types";

export interface PlaceValue {
  text: string;
  /** Set when the user picked a suggestion; the text is then its label. */
  place: Place | null;
}

interface Props {
  label: string;
  value: PlaceValue;
  onChange: (value: PlaceValue) => void;
  placeholder?: string;
  error?: string;
  autoFocus?: boolean;
}

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/** Text box with place suggestions (ARIA combobox pattern). Typing without
 * picking a suggestion is allowed: the server geocodes the text. */
export function PlaceInput({ label, value, onChange, placeholder, error, autoFocus }: Props) {
  const id = useId();
  const listId = `${id}-list`;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const query = useDebounced(value.text.trim(), 250);
  const searching = open && value.place === null && query.length >= 3;

  const { data: results = [], isFetching, isError } = useQuery({
    queryKey: ["geocode", query.toLowerCase()],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled: searching,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });

  const showList = searching && results.length > 0;

  function pick(place: Place) {
    onChange({ text: place.label, place });
    setOpen(false);
    setActive(-1);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!showList) {
      if (e.key === "ArrowDown") setOpen(true);
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (i + 1) % results.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i <= 0 ? results.length - 1 : i - 1));
    } else if (e.key === "Enter" && active >= 0 && results[active]) {
      e.preventDefault();
      pick(results[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  return (
    <div className="field place-input">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="text"
        role="combobox"
        autoComplete="off"
        spellCheck={false}
        autoFocus={autoFocus}
        aria-autocomplete="list"
        aria-expanded={showList}
        aria-controls={listId}
        aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined}
        placeholder={placeholder}
        value={value.text}
        onChange={(e) => {
          onChange({ text: e.target.value, place: null });
          setOpen(true);
          setActive(-1);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {value.place && <span className="place-input__ok" aria-hidden="true" title="Place found" />}
      {searching && isFetching && results.length === 0 && <span className="place-input__busy" aria-hidden="true" />}
      <ul id={listId} role="listbox" className="suggestions" hidden={!showList}>
        {results.map((place, i) => (
          <li
            key={`${place.label}-${place.lat}-${place.lon}`}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === active}
            // mousedown, not click: it fires before the input's blur closes the list
            onMouseDown={(e) => {
              e.preventDefault();
              pick(place);
            }}
            onMouseEnter={() => setActive(i)}
          >
            {place.label}
          </li>
        ))}
      </ul>
      {error ? (
        <p className="field__error" id={`${id}-error`}>
          {error}
        </p>
      ) : (
        searching && isError && <p className="field__hint">Suggestions are unavailable right now; you can still type a place.</p>
      )}
    </div>
  );
}
