import React, { useMemo, useState } from 'react';
import { CalendarDays, CalendarX, AlertTriangle } from 'lucide-react';
import { usePageHeader } from '../components/layout/LayoutContext';
import { Select } from '../components/shared/Select';
import { Skeleton } from '../components/shared/Skeleton';
import { Table } from '../components/shared/Table';
import { CalendarFeedBar } from '../components/calendar/CalendarFeedBar';
import { CalendarDayGroup } from '../components/calendar/CalendarDayGroup';
import { groupByDate, isPast } from '../components/calendar/calendarFormat';
import { useCalendar } from '../hooks/useCalendar';

/**
 * Calendar / upcoming releases (Readarr-parity).
 *
 * Reads GET /api/calendar and groups dated releases by day, splitting recent
 * (past) from upcoming so "what's already out but I'm still missing" and
 * "what's coming" read separately. Each row shows have-vs-missing. The iCal
 * feed (/api/calendar/feed.ics) is surfaced up top for subscribing.
 *
 * Ease-of-use first: one window control + a monitored toggle in the header,
 * always-present loading / empty / error states.
 */

// Forward-window presets. `past_days` stays modest so "recent" doesn't sprawl.
const WINDOWS = [
  { label: 'Next 30 days', past: 7, future: 30 },
  { label: 'Next 90 days', past: 7, future: 90 },
  { label: 'Next 6 months', past: 14, future: 180 },
  { label: 'Next year', past: 30, future: 365 },
] as const;

const SkeletonGroup: React.FC = () => (
  <section className="flex flex-col gap-2">
    <div className="flex items-baseline gap-2.5 px-0.5">
      <Skeleton className="h-4 w-28" />
    </div>
    <Table.Root>
      {Array.from({ length: 3 }).map((_, i) => (
        <Table.Row key={i} template="40px minmax(0,2.6fr) minmax(0,1.3fr) 120px">
          <Table.Cell>
            <Skeleton className="w-10 h-14 rounded-[3px]" />
          </Table.Cell>
          <Table.Cell>
            <Skeleton className="h-4 w-48" />
          </Table.Cell>
          <Table.Cell>
            <Skeleton className="h-4 w-28" />
          </Table.Cell>
          <Table.Cell>
            <Skeleton className="h-4 w-16" />
          </Table.Cell>
        </Table.Row>
      ))}
    </Table.Root>
  </section>
);

const EmptyState: React.FC<{
  icon: React.ReactNode;
  title: string;
  hint: string;
  tone?: 'neutral' | 'error';
}> = ({ icon, title, hint, tone = 'neutral' }) => (
  <div
    className={`rounded-lg border py-16 text-center ${
      tone === 'error' ? 'border-accent-red/30 bg-accent-red/5' : 'border-border bg-bg-secondary'
    }`}
  >
    <div
      className={`mx-auto mb-3 flex justify-center ${
        tone === 'error' ? 'text-accent-red' : 'text-text-tertiary opacity-40'
      }`}
    >
      {icon}
    </div>
    <p className={`text-sm font-medium ${tone === 'error' ? 'text-accent-red' : 'text-text-secondary'}`}>
      {title}
    </p>
    <p className="text-xs text-text-tertiary mt-1">{hint}</p>
  </div>
);

export const Calendar: React.FC = () => {
  const [windowIdx, setWindowIdx] = useState(1); // default: Next 90 days
  const [monitoredOnly, setMonitoredOnly] = useState(true);

  const win = WINDOWS[windowIdx];
  const { data, isLoading, isError, isFetching } = useCalendar({
    pastDays: win.past,
    futureDays: win.future,
    monitoredOnly,
  });

  const items = useMemo(() => data?.items ?? [], [data?.items]);

  const { recent, upcoming } = useMemo(() => {
    const groups = groupByDate(items);
    return {
      recent: groups.filter((g) => isPast(g.date)),
      upcoming: groups.filter((g) => !isPast(g.date)),
    };
  }, [items]);

  const subtitle = isLoading
    ? 'Loading releases…'
    : `${items.length} ${items.length === 1 ? 'release' : 'releases'} · ${win.label.toLowerCase()}`;

  usePageHeader(
    {
      title: 'Calendar',
      subtitle,
      actions: (
        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-2 text-sm text-text-secondary cursor-pointer select-none whitespace-nowrap">
            <input
              type="checkbox"
              checked={monitoredOnly}
              onChange={(e) => setMonitoredOnly(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-border-strong bg-bg-tertiary text-accent focus:ring-1 focus:ring-accent cursor-pointer"
            />
            Monitored only
          </label>
          <Select
            value={windowIdx}
            onChange={(e) => setWindowIdx(Number(e.target.value))}
            aria-label="Time window"
            className="w-44"
          >
            {WINDOWS.map((w, i) => (
              <option key={w.label} value={i}>
                {w.label}
              </option>
            ))}
          </Select>
        </div>
      ),
    },
    [subtitle, monitoredOnly, windowIdx],
  );

  return (
    <div className="p-6 flex flex-col gap-5">
      <CalendarFeedBar />

      {isLoading ? (
        <div className={isFetching ? 'opacity-95' : ''}>
          <div className="flex flex-col gap-6">
            <SkeletonGroup />
            <SkeletonGroup />
          </div>
        </div>
      ) : isError ? (
        <EmptyState
          tone="error"
          icon={<AlertTriangle size={34} />}
          title="Couldn't load the calendar"
          hint="The release schedule is unavailable right now. It'll reconnect automatically."
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<CalendarDays size={36} />}
          title="No upcoming releases"
          hint={
            monitoredOnly
              ? 'No monitored books or audiobooks have a release date in this window. Try a longer window or include unmonitored items.'
              : 'No books or audiobooks have a release date in this window. Try a longer window.'
          }
        />
      ) : (
        <div className={`flex flex-col gap-8 ${isFetching ? 'opacity-95' : ''}`}>
          {/* Recent (already released) */}
          {recent.length > 0 && (
            <div className="flex flex-col gap-4">
              <div className="flex items-center gap-2 text-micro font-semibold uppercase tracking-wide text-text-tertiary">
                <CalendarX size={13} />
                Recently released
              </div>
              <div className="flex flex-col gap-6">
                {recent.map((day) => (
                  <CalendarDayGroup key={day.date} day={day} />
                ))}
              </div>
            </div>
          )}

          {/* Upcoming */}
          {upcoming.length > 0 && (
            <div className="flex flex-col gap-4">
              {recent.length > 0 && (
                <div className="flex items-center gap-2 text-micro font-semibold uppercase tracking-wide text-text-tertiary">
                  <CalendarDays size={13} />
                  Upcoming
                </div>
              )}
              <div className="flex flex-col gap-6">
                {upcoming.map((day) => (
                  <CalendarDayGroup key={day.date} day={day} />
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default Calendar;
