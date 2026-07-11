import type { CalendarItem } from '../../hooks/useCalendar';

/**
 * Date helpers for the calendar view.
 *
 * Release dates arrive as bare `YYYY-MM-DD` strings (no time/zone). We parse
 * them as *local* calendar days — `new Date("2026-06-13")` would be parsed as
 * UTC midnight and can render as the previous day in western zones, so we build
 * the Date from explicit Y/M/D parts instead.
 */

/** Parse a `YYYY-MM-DD` string as a local-midnight Date. */
export function parseLocalDate(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

/** Local-midnight Date for "today". */
function todayLocal(): Date {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate());
}

/** Whole-day delta (date - today), ignoring time of day. Negative = past. */
export function daysFromToday(iso: string): number {
  const ms = parseLocalDate(iso).getTime() - todayLocal().getTime();
  return Math.round(ms / 86_400_000);
}

export function isPast(iso: string): boolean {
  return daysFromToday(iso) < 0;
}

export function isToday(iso: string): boolean {
  return daysFromToday(iso) === 0;
}

/**
 * Friendly heading for a date group:
 *   Today · Tomorrow · Yesterday · "Mon, Jun 16" (year added when not current).
 */
export function dayHeading(iso: string): string {
  const delta = daysFromToday(iso);
  if (delta === 0) return 'Today';
  if (delta === 1) return 'Tomorrow';
  if (delta === -1) return 'Yesterday';
  const d = parseLocalDate(iso);
  return d.toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  });
}

/** Short relative suffix shown beside the heading (e.g. "in 3 days", "5 days ago"). */
export function relativeDayLabel(iso: string): string {
  const delta = daysFromToday(iso);
  if (delta === 0) return '';
  if (delta === 1 || delta === -1) return '';
  if (delta > 1) return `in ${delta} days`;
  return `${Math.abs(delta)} days ago`;
}

export interface CalendarDay {
  /** `YYYY-MM-DD` key for the group. */
  date: string;
  items: CalendarItem[];
}

/**
 * Group items by their `release_date`, preserving the backend's
 * (date, title) sort. Returns ascending day groups.
 */
export function groupByDate(items: CalendarItem[]): CalendarDay[] {
  const map = new Map<string, CalendarItem[]>();
  for (const item of items) {
    const list = map.get(item.release_date);
    if (list) list.push(item);
    else map.set(item.release_date, [item]);
  }
  return Array.from(map.entries())
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([date, dayItems]) => ({ date, items: dayItems }));
}
