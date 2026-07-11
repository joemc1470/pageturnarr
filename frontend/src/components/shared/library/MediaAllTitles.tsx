import React, { useState, useMemo } from 'react';
import { clsx } from 'clsx';
import { MediaCard } from '../media/MediaCard';
import { MediaListRow } from '../media/MediaListRow';
import { MediaDetail } from '../media/MediaDetail';
import { MEDIA, type MediaItem, type MediaKind } from '../media/media';
import { Skeleton } from '../Skeleton';
import { ViewToggle, type ViewMode } from '../ViewToggle';
import { useMediaItems } from '../../../hooks/useMedia';
import { useAuthors } from '../../../hooks/useBooks';
import { usePageHeader, useGlobalSearch } from '../../layout/LayoutContext';

type FilterStatus = 'all' | 'imported' | 'wanted' | 'downloading' | 'missing';
type GroupBy = 'none' | 'author' | 'status';
type SortBy = 'title' | 'author' | 'recent' | 'year';

const STATUS_FILTERS: { id: FilterStatus; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'imported', label: 'Imported' },
  { id: 'wanted', label: 'Wanted' },
  { id: 'downloading', label: 'Downloading' },
  { id: 'missing', label: 'Missing' },
];

const GROUP_OPTIONS: { value: GroupBy; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: 'author', label: 'Author' },
  { value: 'status', label: 'Status' },
];

const SORT_OPTIONS: { value: SortBy; label: string }[] = [
  { value: 'title', label: 'Title (A–Z)' },
  { value: 'author', label: 'Author (A–Z)' },
  { value: 'recent', label: 'Recently Added' },
  { value: 'year', label: 'Year' },
];

// Dense grid of small covers (matches the Library grid) — never a poster wall.
const GRID_CLASS =
  'grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-1';

function GroupHeader({ name, count }: { name: string; count: number }) {
  return (
    <div className="flex items-center gap-3 mb-3">
      <h2 className="text-section-header font-semibold text-text-primary capitalize">{name}</h2>
      <span className="text-micro font-semibold tabular-nums text-text-tertiary bg-bg-elevated px-1.5 py-0.5 rounded">
        {count}
      </span>
      <div className="flex-1 h-px bg-border" />
    </div>
  );
}

interface MediaAllTitlesProps {
  media: MediaKind;
}

/**
 * Flat title grid/list for one media type — the "All Titles" view.
 *
 * Functional redesign (matches Library): a calm segmented status filter with
 * counts, a grid ↔ list view toggle (default grid of small covers), and
 * compact Group-by / Sort-by selects. Grid uses MediaCard; list uses the shared
 * MediaListRow (click → detail). All data wiring is unchanged.
 */
export const MediaAllTitles: React.FC<MediaAllTitlesProps> = ({ media }) => {
  const cfg = MEDIA[media];
  const [filter, setFilter] = useState<FilterStatus>('all');
  const [selected, setSelected] = useState<MediaItem | null>(null);
  const [groupBy, setGroupBy] = useState<GroupBy>('none');
  const [sortBy, setSortBy] = useState<SortBy>('title');
  const [view, setView] = useState<ViewMode>('grid');

  const { data: items, isLoading } = useMediaItems(media);
  const { data: authorsData } = useAuthors();
  const search = useGlobalSearch();
  const authorMap = useMemo(() => {
    const map: Record<number, string> = {};
    for (const a of authorsData ?? []) map[a.id] = a.name;
    return map;
  }, [authorsData]);

  const enriched = useMemo(
    () =>
      (items ?? []).map((b) => ({
        ...b,
        author: b.author || authorMap[b.author_id ?? 0] || 'Unknown Author',
      })),
    [items, authorMap]
  );

  const counts = useMemo(() => {
    const c: Partial<Record<FilterStatus, number>> = { all: enriched.length };
    for (const b of enriched) {
      c[b.status as FilterStatus] = (c[b.status as FilterStatus] ?? 0) + 1;
    }
    return c;
  }, [enriched]);

  const filtered = useMemo(() => {
    let result = enriched;
    if (filter !== 'all') result = result.filter((b) => b.status === filter);
    if (search) {
      const q = search.toLowerCase();
      result = result.filter(
        (b) => b.title.toLowerCase().includes(q) || b.author.toLowerCase().includes(q)
      );
    }
    return result;
  }, [enriched, filter, search]);

  const sorted = useMemo(() => {
    return [...filtered].sort((a, b) => {
      switch (sortBy) {
        case 'title':
          return a.title.localeCompare(b.title);
        case 'author':
          return a.author.localeCompare(b.author);
        case 'recent':
          return (
            new Date(b.created_at ?? 0).getTime() - new Date(a.created_at ?? 0).getTime()
          );
        case 'year':
          return (
            (parseInt(b.publish_date ?? '0') || (b.year ?? 0)) -
            (parseInt(a.publish_date ?? '0') || (a.year ?? 0))
          );
        default:
          return 0;
      }
    });
  }, [filtered, sortBy]);

  const grouped = useMemo(() => {
    if (groupBy === 'none') return null;
    const groups: Record<string, MediaItem[]> = {};
    for (const b of sorted) {
      const key =
        groupBy === 'author'
          ? b.author || 'Unknown Author'
          : groupBy === 'status'
          ? b.status
          : 'Other';
      if (!groups[key]) groups[key] = [];
      groups[key].push(b);
    }
    return Object.entries(groups).sort(([a], [b]) => a.localeCompare(b));
  }, [sorted, groupBy]);

  usePageHeader(
    {
      title: `All ${cfg.label}`,
      subtitle: `${enriched.length} titles`,
      actions: <ViewToggle value={view} onChange={setView} />,
    },
    [cfg.label, enriched.length, view]
  );

  // Render one collection of items in the active view (grid covers or list rows).
  const renderCollection = (collection: MediaItem[]) =>
    view === 'grid' ? (
      <div className={GRID_CLASS}>
        {collection.map((item) => (
          <MediaCard key={item.id} item={item} media={media} onClick={setSelected} />
        ))}
      </div>
    ) : (
      <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
        {collection.map((item) => (
          <MediaListRow key={item.id} item={item} media={media} onClick={setSelected} />
        ))}
      </div>
    );

  const renderLoading = () =>
    view === 'grid' ? (
      <div className={GRID_CLASS}>
        {Array.from({ length: 24 }).map((_, i) => (
          <div key={i} className="flex flex-col gap-2 p-2">
            <Skeleton className="w-full rounded-md" style={{ aspectRatio: '2 / 3' }} />
            <Skeleton className="h-3.5 w-3/4" />
            <Skeleton className="h-3 w-1/2" />
          </div>
        ))}
      </div>
    ) : (
      <div className="rounded-lg border border-border bg-bg-secondary overflow-hidden">
        {Array.from({ length: 10 }).map((_, i) => (
          <div key={i} className="flex items-center gap-3 px-3 h-16 border-b border-border last:border-b-0">
            <Skeleton className="w-10 h-14 rounded-[3px]" />
            <Skeleton className="h-4 w-48" />
            <div className="flex-1" />
            <Skeleton className="h-3.5 w-16" />
          </div>
        ))}
      </div>
    );

  return (
    <>
      {/* Filters + controls row */}
      <div className="flex items-center gap-2 px-5 py-3 flex-shrink-0 flex-wrap border-b border-border">
        <div className="inline-flex items-center rounded-md border border-border-strong overflow-hidden">
          {STATUS_FILTERS.map((f, i) => {
            const count = counts?.[f.id];
            const active = filter === f.id;
            return (
              <button
                key={f.id}
                onClick={() => setFilter(f.id)}
                className={clsx(
                  'inline-flex items-center gap-1.5 h-8 px-3 text-sm font-medium transition-colors duration-150',
                  i > 0 && 'border-l border-border-strong',
                  active
                    ? 'bg-bg-elevated text-text-primary'
                    : 'text-text-secondary hover:text-text-primary hover:bg-bg-secondary'
                )}
              >
                {f.label}
                {count !== undefined && (
                  <span
                    className={clsx(
                      'text-micro font-semibold tabular-nums px-1.5 py-0.5 rounded',
                      active ? 'bg-bg-primary text-text-secondary' : 'bg-bg-elevated text-text-tertiary'
                    )}
                  >
                    {count}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="ml-auto flex items-center gap-2">
          <div className="flex items-center gap-1.5">
            <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary whitespace-nowrap">
              Group
            </span>
            <select
              value={groupBy}
              onChange={(e) => setGroupBy(e.target.value as GroupBy)}
              className="appearance-none bg-bg-tertiary text-text-primary rounded-md border border-border text-xs h-8 pl-2.5 pr-7 cursor-pointer transition-colors duration-150 focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent"
            >
              {GROUP_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
          <div className="w-px h-4 bg-border" />
          <div className="flex items-center gap-1.5">
            <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary whitespace-nowrap">
              Sort
            </span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortBy)}
              className="appearance-none bg-bg-tertiary text-text-primary rounded-md border border-border text-xs h-8 pl-2.5 pr-7 cursor-pointer transition-colors duration-150 focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent"
            >
              {SORT_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto px-5 py-4">
        {isLoading ? (
          renderLoading()
        ) : sorted.length === 0 ? (
          <div className="flex items-center justify-center py-24 text-center">
            <p className="text-sm text-text-secondary">
              No {filter === 'all' ? '' : filter + ' '}
              {cfg.noun} found{search ? ` for “${search}”` : ''}.
            </p>
          </div>
        ) : grouped ? (
          <div className="space-y-8">
            {grouped.map(([groupName, groupItems]) => (
              <section key={groupName}>
                <GroupHeader name={groupName} count={groupItems.length} />
                {renderCollection(groupItems)}
              </section>
            ))}
          </div>
        ) : (
          renderCollection(sorted)
        )}
      </div>

      <MediaDetail media={media} item={selected} isOpen={!!selected} onClose={() => setSelected(null)} />
    </>
  );
};

export default MediaAllTitles;
