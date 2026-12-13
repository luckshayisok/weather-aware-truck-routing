// Display formatting. Times show in the viewer's own time zone.

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m} min`;
  return `${h} h ${String(m).padStart(2, "0")} min`;
}

export function formatMiles(miles: number): string {
  return `${Math.round(miles).toLocaleString("en-US")} mi`;
}

const dayTime = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});

const timeOnly = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

const zone = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" });

export function formatDayTime(value: string | number | Date): string {
  return dayTime.format(new Date(value));
}

export function formatTime(value: string | number | Date): string {
  return timeOnly.format(new Date(value));
}

/** Short name of the viewer's time zone, e.g. "CST" or "GMT+5:30". */
export function localZoneName(at: Date = new Date()): string {
  return zone.formatToParts(at).find((p) => p.type === "timeZoneName")?.value ?? "";
}

/** Value for <input type="datetime-local"> in local time, e.g. "2026-12-14T08:00". */
export function toLocalInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

/** The next whole hour from now: a sensible default departure. */
export function nextWholeHour(now: Date = new Date()): Date {
  const d = new Date(now);
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  return d;
}

export function formatHourOffset(hours: number): string {
  const whole = Math.floor(hours);
  return whole === 0 ? "Departure" : `+${whole} h`;
}
