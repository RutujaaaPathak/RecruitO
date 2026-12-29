/**
 * The API serializes datetimes as naive UTC ("2026-03-10T09:30:00", no offset),
 * but `new Date("2026-03-10T09:30:00")` reads an offset-less date-time as *local*
 * time. That shifts every server value by the viewer's UTC offset: assessment
 * windows, the attempt countdown and `datetime-local` inputs all disagree with
 * the server by hours. These helpers read backend timestamps as the UTC instants
 * they are; formatting into the viewer's zone stays the caller's choice.
 */

const HAS_UTC_OFFSET = /(Z|[+-]\d{2}:?\d{2})$/;

export type ApiDate = string | number | Date | null | undefined;

/** Parse a backend timestamp as UTC. Returns null for missing/invalid values. */
export function parseApiDate(value: ApiDate): Date | null {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value;
  }
  if (typeof value === "number") {
    const fromEpoch = new Date(value);
    return Number.isNaN(fromEpoch.getTime()) ? null : fromEpoch;
  }
  const raw = value.trim();
  const parsed = new Date(HAS_UTC_OFFSET.test(raw) ? raw : `${raw}Z`);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

/** A backend timestamp as a Date for display. An unusable value gives an Invalid Date, as `new Date` does. */
export const apiDate = (value: ApiDate): Date => parseApiDate(value) ?? new Date(NaN);

/** Epoch milliseconds of a backend timestamp, or null when unusable. */
export function apiTime(value: ApiDate): number | null {
  return parseApiDate(value)?.getTime() ?? null;
}

/** Indian recruitment is the default. A deadline without a chosen timezone ends with the day in India. */
export const DEFAULT_ZONE = "Asia/Kolkata";

const minute = (at: Date, zone?: string, withZone = false): string => at.toLocaleString(undefined,
  { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", ...(zone ? { timeZone: zone } : {}), ...(withZone ? { timeZoneName: "long" } : {}) });

/**
 * The last minute to apply, in the employer's timezone, and in the reader's own when the clocks differ.
 * `closesAt` is the UTC moment after the last day. Without it only the calendar day is known.
 */
export function deadlineText(day: string | null | undefined, closesAt: ApiDate, zone?: string | null): string {
  if (!day) return "";
  const end = apiTime(closesAt);
  if (end === null) return new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });
  const last = new Date(end - 60_000), there = zone || DEFAULT_ZONE;
  const mine = minute(last);
  return minute(last, there, true) + (mine === minute(last, there) ? "" : ` (${mine} your time)`);
}

/** True once the deadline has ended. The server decides again when an application is sent. */
export const deadlinePassed = (closesAt: ApiDate): boolean => {
  const end = apiTime(closesAt);
  return end !== null && end <= Date.now();
};

/** Local `datetime-local` input value ("2026-03-10T15:30") for a backend timestamp. */
export function toDateTimeLocalInput(value: ApiDate): string {
  const date = parseApiDate(value);
  if (!date) return "";
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
