import React from 'react';
import { Link } from 'react-router-dom';
import { clsx } from 'clsx';
import { Cover } from '../shared/Cover';
import { Table } from '../shared/Table';
import { FileStatusBadge, MediaTag } from './CalendarBadges';
import { dayHeading, isToday, isPast, relativeDayLabel, type CalendarDay } from './calendarFormat';
import type { CalendarItem } from '../../hooks/useCalendar';

/**
 * One date group in the calendar: a sticky-feeling day header (Today / Tomorrow
 * / weekday) over a compact table of that day's releases. One row per release —
 * cover, media tag + title, author, and the have-vs-missing status.
 */

/** header (cover) · title · author · status */
const GRID = '40px minmax(0,2.6fr) minmax(0,1.3fr) 120px';

const Head: React.FC = () => (
  <Table.Header template={GRID}>
    <Table.HeaderCell />
    <Table.HeaderCell>Title</Table.HeaderCell>
    <Table.HeaderCell>Author</Table.HeaderCell>
    <Table.HeaderCell>Status</Table.HeaderCell>
  </Table.Header>
);

const Row: React.FC<{ item: CalendarItem }> = ({ item }) => (
  <Table.Row template={GRID} muted={item.file_status === 'has-file'}>
    <Table.Cell>
      <Cover
        src={item.cover_url}
        alt={item.title}
        kind={item.media === 'audiobook' ? 'audio' : 'book'}
      />
    </Table.Cell>

    {/* Media tag + title */}
    <Table.Cell>
      <div className="flex items-center gap-2 min-w-0">
        <MediaTag media={item.media} />
        <span
          className="text-card-title font-medium text-text-primary truncate"
          title={item.title}
        >
          {item.title}
        </span>
      </div>
    </Table.Cell>

    {/* Author — links to the author detail when we have an id */}
    <Table.Cell>
      {item.author ? (
        item.author_id != null ? (
          <Link
            to={`/books/author/${item.author_id}`}
            className="text-sm text-text-secondary hover:text-accent truncate block transition-colors duration-150"
            title={item.author}
          >
            {item.author}
          </Link>
        ) : (
          <span className="text-sm text-text-secondary truncate block" title={item.author}>
            {item.author}
          </span>
        )
      ) : (
        <span className="text-sm text-text-tertiary">—</span>
      )}
    </Table.Cell>

    {/* Have vs missing */}
    <Table.Cell>
      <FileStatusBadge status={item.file_status} />
    </Table.Cell>
  </Table.Row>
);

export const CalendarDayGroup: React.FC<{ day: CalendarDay }> = ({ day }) => {
  const today = isToday(day.date);
  const past = isPast(day.date);
  const rel = relativeDayLabel(day.date);
  const missing = day.items.filter((i) => i.file_status === 'missing').length;

  return (
    <section className="flex flex-col gap-2">
      {/* Day header */}
      <div className="flex items-baseline gap-2.5 px-0.5">
        <h2
          className={clsx(
            'text-section-header font-semibold tracking-tight',
            today ? 'text-accent' : past ? 'text-text-tertiary' : 'text-text-primary',
          )}
        >
          {dayHeading(day.date)}
        </h2>
        {rel && <span className="text-xs text-text-tertiary tabular-nums">{rel}</span>}
        <span className="ml-auto text-xs text-text-tertiary tabular-nums">
          {day.items.length} {day.items.length === 1 ? 'release' : 'releases'}
          {missing > 0 && (
            <span className="text-accent-red/80"> · {missing} missing</span>
          )}
        </span>
      </div>

      {/* Releases table */}
      <Table.Root>
        <Head />
        {day.items.map((item) => (
          <Row key={`${item.media}-${item.id}`} item={item} />
        ))}
      </Table.Root>
    </section>
  );
};

export default CalendarDayGroup;
