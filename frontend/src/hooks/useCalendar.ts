import { useQuery } from '@tanstack/react-query';
import api from '../api/client';
import { getApiKey } from '../api/authKey';

/**
 * Calendar / upcoming-releases data.
 *
 * Mirrors the backend `CalendarResponse` (GET /api/calendar):
 *   { start, end, count, items: CalendarItem[] }
 * where each item carries its media kind, the entity's own status, and a
 * derived `file_status` (has-file vs missing) — the Readarr "do I have it?"
 * signal the page renders per row.
 */

export type CalendarMedia = 'book' | 'audiobook';
export type CalendarFileStatus = 'has-file' | 'missing';

export interface CalendarItem {
  id: number;
  media: CalendarMedia;
  title: string;
  author: string | null;
  author_id: number | null;
  /** ISO date string, `YYYY-MM-DD` (the release / publish day). */
  release_date: string;
  /** The entity's own status (wanted / imported / downloading / …). */
  status: string;
  file_status: CalendarFileStatus;
  monitored: boolean;
  cover_url: string | null;
}

export interface CalendarResponse {
  /** Window start, `YYYY-MM-DD`. */
  start: string;
  /** Window end, `YYYY-MM-DD`. */
  end: string;
  count: number;
  items: CalendarItem[];
}

export interface CalendarParams {
  /** Days of history to include (default 7, matches backend). */
  pastDays?: number;
  /** Days ahead to include (default 90, matches backend). */
  futureDays?: number;
  /** Restrict to monitored items (default true, matches backend). */
  monitoredOnly?: boolean;
}

/** Path to the iCal feed (subscribable in Google Calendar etc.). */
export const CALENDAR_FEED_PATH = '/api/calendar/feed.ics';

/**
 * Absolute feed URL for the current origin — what users paste into a
 * calendar app. Calendar clients can't send the X-Api-Key header, so the
 * key rides along as the ?apikey= query param the backend auth also
 * accepts. Without it the feed 401s under default auth.
 */
export function calendarFeedUrl(): string {
  if (typeof window === 'undefined') return CALENDAR_FEED_PATH;
  const base = `${window.location.origin}${CALENDAR_FEED_PATH}`;
  const key = getApiKey();
  return key ? `${base}?apikey=${encodeURIComponent(key)}` : base;
}

export function useCalendar(params: CalendarParams = {}) {
  const { pastDays = 7, futureDays = 90, monitoredOnly = true } = params;

  return useQuery<CalendarResponse>({
    queryKey: ['calendar', pastDays, futureDays, monitoredOnly],
    queryFn: async () => {
      const r = await api.get('/calendar', {
        params: {
          past_days: pastDays,
          future_days: futureDays,
          monitored_only: monitoredOnly,
        },
      });
      const d = r.data ?? {};
      return {
        start: d.start ?? '',
        end: d.end ?? '',
        count: d.count ?? (Array.isArray(d.items) ? d.items.length : 0),
        items: Array.isArray(d.items) ? (d.items as CalendarItem[]) : [],
      };
    },
    staleTime: 60_000,
    retry: false,
  });
}
